"""状态机共享状态定义。

与 Java 端 KnowledgeState 严格同构（shared/STATE_MACHINE.md）。

★ 新增字段（Agentic 扩展）：
- agent_mode: 当前激活的 Agent 范式（None / react / plan_execute）
- plan_steps: Plan-Execute 的 plan 列表
- plan_exhausted: Executor 标记 plan 已耗尽
- executed_step_idx: 最近执行的步骤 idx
- replan_count: 重规划次数
- plan_error: Planner/Replanner 异常信息
- visited_actions: ReAct 循环检测用的 action 名列表
- agent_history: ReAct / Plan-Execute 每步执行记录
"""
from __future__ import annotations

import operator
from typing import Annotated, Any, Literal, Optional, TypedDict


class KnowledgeState(TypedDict, total=False):
    """知识库问答状态机共享状态。

    字段顺序与 Java 端 net.acabridge.kb.graph.KnowledgeState 严格对齐。
    """

    # ===== 用户上下文 =====
    user_id: int
    user_role_keys: list[str]
    user_perms: list[str]
    user_dept_ids: list[int]

    # ===== 输入 =====
    query: str
    chat_history: list[dict[str, Any]]
    # ★ v4: 所属知识库（默认 "default"）
    kb_id: str

    # ===== Router =====
    intent: str

    # ===== Rewrite =====
    rewritten_query: str
    rewrite_count: int

    # ===== 召回 =====
    retrieved_docs: list[dict[str, Any]]

    # ===== 权限过滤 =====
    filtered_docs: list[dict[str, Any]]

    # ===== Grader =====
    graded_docs: list[dict[str, Any]]
    avg_relevance_score: float

    # ===== Human-in-the-Loop =====
    needs_human_review: bool
    human_review_result: Optional[str]

    # ===== 输出 =====
    answer: str
    cited_doc_ids: list[int]

    # ===== 审计 =====
    tool_calls: list[dict[str, Any]]
    audit_log: Annotated[list[dict[str, Any]], operator.add]
    start_time: float

    # ★ ===== Agentic 扩展（v2 新增，与 Java 端对齐）=====
    agent_mode: Optional[Literal["react", "plan_execute"]]
    plan_steps: list[dict[str, Any]]
    plan_exhausted: bool
    executed_step_idx: Optional[int]
    replan_count: int
    plan_error: Optional[str]
    visited_actions: Annotated[list[str], operator.add]
    agent_history: list[dict[str, Any]]