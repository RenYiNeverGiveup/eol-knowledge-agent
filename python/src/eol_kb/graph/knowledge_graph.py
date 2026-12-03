"""★ LangGraph 状态机组装（Python 端 · langgraph 官方包）。

与 Java 端 KnowledgeGraph.java 双端同构，API 95% 一致：
- Python: add_node / add_edge / add_conditional_edges
- Java:   addNode / addEdge / addConditionalEdges

★ v2 扩展：
- Router 后增加 conditional edge，按 intent + query 特征分流到 Agentic 分支
- ReAct / Plan-Execute 子图作为可选分支挂载
- 路由策略：默认走原 8 节点；含「帮我/规划/执行」等关键词走 ReAct；复杂多步任务走 Plan-Execute
"""
from __future__ import annotations

import logging
import time
from typing import Any, Optional

from langgraph.graph import END, StateGraph

from eol_kb.graph.nodes.audit import AuditNode
from eol_kb.graph.nodes.executor_node import ExecutorNode
from eol_kb.graph.nodes.grader import GraderNode
from eol_kb.graph.nodes.human_review import HumanReviewNode
from eol_kb.graph.nodes.permission import PermissionNode
from eol_kb.graph.nodes.planner_node import PlannerNode
from eol_kb.graph.nodes.react_node import ReactNode
from eol_kb.graph.nodes.replanner_node import ReplannerNode
from eol_kb.graph.nodes.rewrite import RewriteNode
from eol_kb.graph.nodes.retriever import RetrieverNode
from eol_kb.graph.nodes.router import RouterNode
from eol_kb.graph.nodes.writer import WriterNode
from eol_kb.graph.state import KnowledgeState

logger = logging.getLogger(__name__)


# 节点名常量（与 Java 端 KnowledgeGraph.java 保持一致）
NODE_ROUTER = "router"
NODE_PERMISSION = "permission"
NODE_RETRIEVER = "retriever"
NODE_GRADER = "grader"
NODE_REWRITE = "rewrite"
NODE_HUMAN_REVIEW = "human_review"
NODE_WRITER = "writer"
NODE_AUDIT = "audit"
# ★ v2 新增 Agentic 节点
NODE_REACT = "react"
NODE_PLANNER = "planner"
NODE_EXECUTOR = "executor"
NODE_REPLANNER = "replanner"


# 默认触发 Agentic 分支的关键词（生产配置在 Settings.agentic_route_keywords）
_AGENTIC_KEYWORDS = ("帮我", "规划", "执行", "分析", "对比")


def _route_after_router(state: KnowledgeState) -> str:
    """★ v2 新增：Router 后的 conditional edge 路由。

    路由策略：
    1. intent=="code" 或 query 含 Agentic 关键词 → react
    2. query 长度 > 50 且包含"步骤/首先/然后" → plan_execute
    3. 默认 → permission（保留原行为）
    """
    query = state.get("query", "") or ""
    intent = state.get("intent", "") or ""

    # 强信号：intent 已经是 code 类
    if intent == "code":
        return NODE_REACT

    # 关键词命中
    if any(kw in query for kw in _AGENTIC_KEYWORDS):
        # 进一步判断：复杂任务（多步）走 plan_execute
        if len(query) > 50 and any(s in query for s in ("步骤", "首先", "然后", "再", "最后")):
            return NODE_PLANNER
        return NODE_REACT

    return NODE_PERMISSION


def _route_after_grader(state: KnowledgeState) -> str:
    """条件边：根据 avg_relevance_score 决定下一步。"""
    score = state.get("avg_relevance_score") or 0.0
    if score < 0.3:
        return NODE_REWRITE
    if score < 0.7:
        return NODE_HUMAN_REVIEW
    return NODE_WRITER


def _route_after_human_review(state: KnowledgeState) -> str:
    """HumanReview 决策路由：approved → Writer，rejected → Rewrite（限次）。"""
    approved = bool(state.get("human_review_approved"))
    if approved:
        return NODE_WRITER
    rewrite_count = int(state.get("rewrite_count") or 0)
    max_rewrite = int(state.get("max_rewrite") or 3)
    if rewrite_count < max_rewrite:
        return NODE_REWRITE
    return NODE_WRITER  # 超过最大重试：降级进入 Writer


def _route_after_executor(state: KnowledgeState) -> str:
    """Executor 后路由：plan 耗尽 → Writer；否则 → Replanner 重规划。"""
    if state.get("plan_exhausted") or state.get("plan_error"):
        return NODE_WRITER
    # 简化策略：每步都先过 Replanner（Replanner 自己判断是否需要重规划）
    return NODE_REPLANNER


def _route_after_replanner(state: KnowledgeState) -> str:
    """Replanner 后回到 Executor 继续执行。"""
    return NODE_EXECUTOR


def build_knowledge_graph(
    router: RouterNode,
    permission: PermissionNode,
    retriever: RetrieverNode,
    grader: GraderNode,
    rewrite: RewriteNode,
    human_review: HumanReviewNode,
    writer: WriterNode,
    audit: AuditNode,
    react_node: Optional[ReactNode] = None,
    planner_node: Optional[PlannerNode] = None,
    executor_node: Optional[ExecutorNode] = None,
    replanner_node: Optional[ReplannerNode] = None,
    enable_agentic: bool = False,
    checkpointer=None,
):
    """构建知识库状态机（v2 · 支持可选 Agentic 分支）。

    Args:
        enable_agentic: 是否启用 Agentic 分支（Router 后条件边）
        react_node / planner_node / executor_node / replanner_node: Agentic 节点
            仅在 enable_agentic=True 时被注册

    与 Java 端 KnowledgeGraph.knowledgeCompiledGraph() 同构。
    """
    graph = StateGraph(KnowledgeState)

    # 注册原 8 节点
    graph.add_node(NODE_ROUTER, router)
    graph.add_node(NODE_PERMISSION, permission)
    graph.add_node(NODE_RETRIEVER, retriever)
    graph.add_node(NODE_GRADER, grader)
    graph.add_node(NODE_REWRITE, rewrite)
    graph.add_node(NODE_HUMAN_REVIEW, human_review)
    graph.add_node(NODE_WRITER, writer)
    graph.add_node(NODE_AUDIT, audit)

    # ★ v2: 可选注册 Agentic 节点
    if enable_agentic:
        if react_node:
            graph.add_node(NODE_REACT, react_node)
        if planner_node:
            graph.add_node(NODE_PLANNER, planner_node)
        if executor_node:
            graph.add_node(NODE_EXECUTOR, executor_node)
        if replanner_node:
            graph.add_node(NODE_REPLANNER, replanner_node)

    graph.set_entry_point(NODE_ROUTER)

    # ★ v2: Router 后 conditional edge（启用时）/ add_edge（关闭时保持原行为）
    if enable_agentic:
        graph.add_conditional_edges(
            NODE_ROUTER,
            _route_after_router,
            {
                NODE_PERMISSION: NODE_PERMISSION,
                NODE_REACT: NODE_REACT,
                NODE_PLANNER: NODE_PLANNER,
            },
        )
        # Agentic 分支收尾 → Audit
        if react_node:
            graph.add_edge(NODE_REACT, NODE_AUDIT)
        if planner_node and executor_node and replanner_node:
            graph.add_conditional_edges(
                NODE_EXECUTOR,
                _route_after_executor,
                {
                    NODE_WRITER: NODE_WRITER,
                    NODE_REPLANNER: NODE_REPLANNER,
                },
            )
            graph.add_conditional_edges(
                NODE_REPLANNER,
                _route_after_replanner,
                {NODE_EXECUTOR: NODE_EXECUTOR},
            )
            graph.add_edge(NODE_PLANNER, NODE_EXECUTOR)
            graph.add_edge(NODE_EXECUTOR, NODE_WRITER)  # fallback
    else:
        graph.add_edge(NODE_ROUTER, NODE_PERMISSION)

    # 原 8 节点主路径
    graph.add_edge(NODE_PERMISSION, NODE_RETRIEVER)
    graph.add_edge(NODE_RETRIEVER, NODE_GRADER)

    graph.add_conditional_edges(
        NODE_GRADER,
        _route_after_grader,
        {
            NODE_REWRITE: NODE_REWRITE,
            NODE_HUMAN_REVIEW: NODE_HUMAN_REVIEW,
            NODE_WRITER: NODE_WRITER,
        },
    )

    graph.add_edge(NODE_REWRITE, NODE_RETRIEVER)

    graph.add_conditional_edges(
        NODE_HUMAN_REVIEW,
        _route_after_human_review,
        {
            NODE_WRITER: NODE_WRITER,
            NODE_REWRITE: NODE_REWRITE,
        },
    )

    graph.add_edge(NODE_WRITER, NODE_AUDIT)
    graph.add_edge(NODE_AUDIT, END)

    return graph.compile(checkpointer=checkpointer)


async def run_knowledge_query(
    app,
    user_id: int,
    query: str,
    chat_history: list[dict[str, Any]] | None = None,
    thread_id: str | None = None,
    source: str = "web",
    kb_id: str | None = None,
) -> dict[str, Any]:
    """便捷调用：执行一次知识库问答。

    与 Java 端 KnowledgeBotController.ask 同构。

    ★ v4: 新增 kb_id 参数，传入 LangGraph state 控制 RetrieverNode 按 KB 过滤。
    """
    config = {"configurable": {"thread_id": thread_id or f"user-{user_id}-{int(time.time())}"}}
    input_state: dict[str, Any] = {
        "user_id": user_id,
        "query": query,
        "chat_history": chat_history or [],
        "start_time": time.time(),
        "source": source,
    }
    if kb_id:
        input_state["kb_id"] = kb_id
    final_state = await app.ainvoke(input_state, config=config)
    return {
        "answer": final_state.get("answer", ""),
        "intent": final_state.get("intent", ""),
        "cited_doc_ids": final_state.get("cited_doc_ids", []),
        "audit_log": final_state.get("audit_log", []),
        "duration_ms": int(
            (time.time() - final_state.get("start_time", time.time())) * 1000
        ),
    }
