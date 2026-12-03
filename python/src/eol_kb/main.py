"""eol-knowledge-agent · FastAPI 入口（生产级 · v2 Agentic 扩展）。

启动方式：
    cd eol-knowledge-agent/python
    pip install -e .
    uvicorn eol_kb.main:app --reload --port 18091

★ 路由清单（与 Java 端对齐 + v2 Agentic 扩展）：
- POST /kb/ask                  知识库问答（LangGraph 状态机）
- POST /agent/react             ReAct 范式问答
- POST /agent/plan              Plan-Execute 范式问答
- POST /agent/tools/call        单 Tool 调试
- GET  /agent/tools/list        列出所有 Tool schema
- POST /agent/tools/reload      热加载
- GET  /agent/react/stream      ReAct 流式（SSE）
- GET  /agent/plan/stream       Plan-Execute 流式（SSE）
- GET  /agent/state/{tid}       查询上下文状态
- GET  /agent/demo              返回前端 HTML 页面
- POST /kb/bot/dingtalk         钉钉机器人 webhook
- POST /kb/bot/feishu           飞书机器人 webhook
- POST /kb/review/decide        人工审批决策
- POST /kb/review/pending       查询待审批列表
- POST /internal/kb/sync/full   触发全量同步
- POST /internal/kb/sync/incremental  触发增量同步
- GET  /health                  健康检查
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, Field

from eol_kb.agents.plan_execute import run_plan_execute
from eol_kb.agents.react import run_react, stream_react
from eol_kb.audit.audit_service import AuditService
from eol_kb.config.settings import get_settings
from eol_kb.kb.models import (
        DocumentInfo,
        KbCreateRequest,
        KbInfo,
        UploadResponse,
    )
from eol_kb.kb.repository import KbRepository
from eol_kb.kb.streaming import (
        stream_kb_rag_tokens,
        stream_react_compat,
    )
from eol_kb.kb.upload_service import UploadService
from eol_kb.graph.knowledge_graph import (
    build_knowledge_graph,
    run_knowledge_query,
)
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
from eol_kb.indexer.bm25_retriever import EsBm25Retriever
from eol_kb.indexer.bge_reranker import BgeReranker
from eol_kb.indexer.es_hybrid_retriever import EsHybridRetriever
from eol_kb.indexer.es_vector_store import EsVectorStore
from eol_kb.embedding.embedding_service import EmbeddingService
from eol_kb.memory.long_term import LongTermMemory
from eol_kb.memory.short_term import ShortTermMemory
from eol_kb.memory.token_window import TokenWindow
from eol_kb.permission.client import OperatingCenterClient
from eol_kb.permission.filter import DocumentPermissionFilter
from eol_kb.review.human_review_service import HumanReviewService
from eol_kb.splitter.text_splitter import StructureAwareTextSplitter
from eol_kb.sync.document_sync_service import DocumentSyncService
from eol_kb.tools.builtin import build_default_registry
from eol_kb.tools.custom_tool_loader import (
    ToolASTValidationError,
    execute_user_tool,
    validate_source,
)
from eol_kb.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


# ============================================================
# 应用生命周期
# ============================================================
def _safe_call(name: str, fn, default=None):
    """★ 包装：服务启动失败不阻塞，仅记 warning。"""
    try:
        return fn()
    except Exception as e:
        logger.warning("[Lifespan] %s 启动失败，使用占位实现：%s", name, e)
        return default


@asynccontextmanager
async def lifespan(app: FastAPI):
    """启动：装配 LLM / 检索器 / 权限 / 审批 / 审计 / 同步服务 + v2 Agentic 组件。

    ★ v3 改造：每个外部依赖启动用 try/except 包装，单个失败不影响整体启动
    （演示场景下 Milvus / ES / Redis 未启动也能跑 chat + tool API）
    """
    settings = get_settings()
    logger.info("🚀 启动 eol-knowledge-agent (Python 端 · v3 Agentic + 统一 UX)...")

    # 1. LLM（必启动）
    llm = ChatOpenAI(
        model=settings.llm_model,
        temperature=settings.llm_temperature,
        api_key=settings.dashscope_api_key,
        base_url=settings.dashscope_base_url,
    )

    # 2. Embedding + ES（BM25 + dense_vector） + Reranker（可降级）
    embedding_service = _safe_call(
        "EmbeddingService",
        lambda: EmbeddingService(
            api_key=settings.dashscope_api_key, redis_url=settings.redis_url
        ),
    )
    bm25_retriever = _safe_call(
        "EsBm25Retriever",
        lambda: EsBm25Retriever(
            es_host=settings.es_url,
            es_username=settings.es_username or None,
            es_password=settings.es_password or None,
            embedding_dim=settings.es_embedding_dim,
            hnsw_m=settings.es_hnsw_m,
            hnsw_ef_construction=settings.es_hnsw_ef_construction,
        ),
    )
    # ★ v5: EsVectorStore 复用 bm25_retriever 的 ES 客户端（同索引）
    vector_store = _safe_call(
        "EsVectorStore",
        lambda: EsVectorStore(
            es=bm25_retriever.es,
            index_name=bm25_retriever.index_name,
            dim=settings.es_embedding_dim,
            hnsw_m=settings.es_hnsw_m,
            hnsw_ef_construction=settings.es_hnsw_ef_construction,
        )
        if bm25_retriever
        else None,
    )
    bge_reranker = _safe_call(
        "BgeReranker",
        lambda: BgeReranker(
            mode=settings.bge_mode,
            http_url=settings.bge_http_url,
            model_path=settings.bge_model_path or None,
        ),
    )
    if all([bm25_retriever, vector_store, bge_reranker, embedding_service]):
        hybrid_retriever = EsHybridRetriever(
            bm25_retriever=bm25_retriever,
            vector_store=vector_store,
            bge_reranker=bge_reranker,
            embedding_service=embedding_service,
            bm25_weight=settings.bm25_weight,
            vector_weight=settings.vector_weight,
        )
    else:
        # 降级：返回空 retriever（仅占位）
        hybrid_retriever = None
        logger.warning("[Lifespan] 混合检索器降级为 None（外部依赖未启动）")

    # 3. 权限客户端
    op_center_client = _safe_call(
        "OperatingCenterClient",
        lambda: OperatingCenterClient(java_base_url=settings.java_base_url),
    )
    doc_filter = DocumentPermissionFilter()

    # 4. 人工审批服务
    review_service = _safe_call(
        "HumanReviewService",
        lambda: HumanReviewService(
            redis_url=settings.redis_url,
            timeout_seconds=settings.review_timeout_seconds,
            approval_chat_id=settings.kb_approval_chat_id,
        ),
    )

    # 5. 审计服务
    audit_service = _safe_call(
        "AuditService",
        lambda: AuditService(
            es_url=settings.audit_es_url,
            es_index=settings.audit_es_index,
            es_enabled=settings.audit_es_enabled,
            mysql_enabled=settings.audit_mysql_enabled,
            mysql_dsn=settings.audit_mysql_dsn,
        ),
    )
    if audit_service and hasattr(audit_service, "start"):
        try:
            await audit_service.start()
        except Exception as e:
            logger.warning("[Lifespan] AuditService.start() 失败：%s", e)

    # 6. ★ v2: Tool Registry + 11 个内置工具（部分可降级）
    tool_registry: ToolRegistry = build_default_registry(
        retriever=hybrid_retriever,
        op_center_client=op_center_client,
        audit_service=audit_service,
    )

    # 7. ★ v2: 上下文管理（short/long-term/token window）
    short_term = _safe_call(
        "ShortTermMemory",
        lambda: ShortTermMemory(
            redis_url=settings.redis_url,
            max_messages=settings.short_term_max_messages * 2,
        ),
    )
    long_term = _safe_call(
        "LongTermMemory",
        lambda: LongTermMemory(
            redis_url=settings.redis_url,
            ttl_days=settings.long_term_ttl_days,
        ),
    )
    token_window = TokenWindow(
        model=settings.llm_model,
        max_tokens=settings.token_window_max,
    )

    # 8. 构建 LangGraph 状态机（含 v2 Agentic 节点）
    # 演示模式：缺少 retriever 时不构建完整 LangGraph，但 Agentic 端点照常工作
    knowledge_app = None
    try:
        if hybrid_retriever and op_center_client and review_service and audit_service:
            knowledge_app = build_knowledge_graph(
                router=RouterNode(llm=llm),
                permission=PermissionNode(op_center_client=op_center_client, doc_filter=doc_filter),
                retriever=RetrieverNode(hybrid_retriever=hybrid_retriever),
                grader=GraderNode(llm=llm),
                rewrite=RewriteNode(llm=llm),
                human_review=HumanReviewNode(review_service=review_service),
                writer=WriterNode(llm=llm),
                audit=AuditNode(audit_service=audit_service),
                react_node=ReactNode(
                    llm=llm,
                    registry=tool_registry,
                    max_steps=settings.react_max_steps,
                    loop_threshold=settings.react_loop_threshold,
                ),
                planner_node=PlannerNode(llm=llm, registry=tool_registry),
                executor_node=ExecutorNode(registry=tool_registry),
                replanner_node=ReplannerNode(llm=llm, replan_interval=settings.plan_replan_interval),
                enable_agentic=True,
            )
        else:
            logger.warning("[Lifespan] LangGraph 状态机构建跳过（依赖缺失），仅启用 Agentic API")
    except Exception as e:
        logger.exception("[Lifespan] LangGraph 构建失败：%s", e)
        knowledge_app = None

    # 9. ★ v4: KB 仓库 + 上传服务
    kb_repo = KbRepository(redis_client=None)
    kb_repo.ensure_default_kb()
    upload_service = UploadService(
        sync_service=None,  # 暂未注入完整 sync_service；下面尝试装配
        repo=kb_repo,
    )
    # 尝试装配 DocumentSyncService（需要 parsers/splitter/embedder/store）
    try:
        from eol_kb.parser.docx_parser import DocxParser
        from eol_kb.parser.image_parser import ImageParser
        from eol_kb.parser.markdown_parser import MarkdownParser
        from eol_kb.parser.pdf_parser import PdfParser
        from eol_kb.parser.pptx_parser import PptxParser
        from eol_kb.parser.xlsx_parser import XlsxParser
        from eol_kb.sync.document_sync_service import DocumentSyncService

        parsers = [
            PdfParser(),
            DocxParser(),
            XlsxParser(),
            PptxParser(),
            MarkdownParser(),
            ImageParser(),
        ]
        if all([embedding_service, vector_store]):
            sync_service = DocumentSyncService(
                sources=[],
                parsers=parsers,
                splitter=app.state.splitter,
                embedding_service=embedding_service,
                vector_store=vector_store,
            )
            upload_service = UploadService(
                sync_service=sync_service,
                repo=kb_repo,
                parsers=parsers,
            )
            logger.info("[Lifespan] DocumentSyncService + UploadService 装配完成")
    except Exception as e:
        logger.warning("[Lifespan] UploadService 降级（依赖不完整）: %s", e)

    # 9. 保存到 app.state
    app.state.settings = settings
    app.state.llm = llm
    app.state.knowledge_app = knowledge_app
    app.state.op_center_client = op_center_client
    app.state.review_service = review_service
    app.state.audit_service = audit_service
    app.state.embedding_service = embedding_service
    app.state.vector_store = vector_store
    # ★ v5: 兼容旧 key（KB 删除端点仍用 milvus_store 引用，保留别名）
    app.state.milvus_store = vector_store
    app.state.bm25_retriever = bm25_retriever
    app.state.splitter = StructureAwareTextSplitter()
    app.state.tool_registry = tool_registry
    app.state.short_term = short_term
    app.state.long_term = long_term
    app.state.token_window = token_window
    # ★ v4: KB 仓库 + UploadService
    app.state.kb_repo = kb_repo
    app.state.upload_service = upload_service

    logger.info(
        "✅ LangGraph 状态机 v2 已编译（含 8 节点 + 4 Agentic 节点 + 11 个 Tool + 上下文管理）"
    )

    yield

    # 清理（每个组件单独 try/except，演示模式部分组件为 None）
    async def _safe_close(name: str, obj, method: str = "aclose"):
        if obj is None:
            return
        try:
            await getattr(obj, method)()
        except Exception as e:
            logger.warning("[Lifespan] %s 关闭失败：%s", name, e)

    await _safe_close("OperatingCenterClient", op_center_client, "aclose")
    await _safe_close("HumanReviewService", review_service, "close")
    await _safe_close("AuditService", audit_service, "close")
    await _safe_close("EmbeddingService", embedding_service, "close")
    await _safe_close("ShortTermMemory", short_term, "close")
    await _safe_close("LongTermMemory", long_term, "close")


app = FastAPI(
    title="eol-knowledge-agent",
    description="企业内部知识库 Agent · LangGraph Python 端实现",
    version="0.1.0",
    lifespan=lifespan,
)


# ============================================================
# 数据模型
# ============================================================
class AskRequest(BaseModel):
    user_id: int
    query: str
    chat_history: list[dict[str, Any]] | None = None
    thread_id: str | None = None


class AskResponse(BaseModel):
    answer: str
    intent: str
    cited_doc_ids: list[int]
    duration_ms: int


class DingtalkPayload(BaseModel):
    """钉钉机器人回调 payload（简化版）。"""

    content: dict[str, Any] | None = None
    senderId: str | None = None
    senderNick: str | None = None
    timestamp: str | None = None
    sign: str | None = None


class DingtalkMarkdownResponse(BaseModel):
    msgtype: str = "markdown"
    markdown: dict[str, str]


class ReviewDecideRequest(BaseModel):
    review_id: str
    decision: str  # approved / rejected
    approver: str
    comment: str = ""


# ============================================================
# 知识库问答
# ============================================================
@app.post("/kb/ask", response_model=AskResponse)
async def ask(req: AskRequest):
    """知识库问答主入口（与 Java 端 /kb/ask 同构）"""
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="query 不能为空")

    if app.state.knowledge_app is None:
        raise HTTPException(
            status_code=503,
            detail="LangGraph 状态机未启动（依赖 Milvus / ES / Redis 缺失），请使用 /agent/chat 端点",
        )

    try:
        result = await run_knowledge_query(
            app=app.state.knowledge_app,
            user_id=req.user_id,
            query=req.query,
            chat_history=req.chat_history,
            thread_id=req.thread_id,
        )
        return AskResponse(
            answer=result["answer"],
            intent=result["intent"],
            cited_doc_ids=result["cited_doc_ids"],
            duration_ms=result["duration_ms"],
        )
    except Exception as e:
        logger.error("[/kb/ask] 问答失败: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================
# 钉钉机器人 Webhook
# ============================================================
@app.post("/kb/bot/dingtalk", response_model=DingtalkMarkdownResponse)
async def dingtalk_webhook(payload: DingtalkPayload):
    """钉钉机器人消息回调（与 Java 端 DingtalkBotController 同构）。"""
    logger.info("[DingtalkBot] 收到回调 senderId=%s", payload.senderId)

    try:
        # 1. 签名校验（生产环境）
        # TODO: verify_sign(payload.timestamp, payload.sign, app_secret)

        # 2. 提取消息内容
        content = payload.content or {}
        text = (content.get("text") or "").strip()
        sender_nick = payload.senderNick or "同学"

        # 3. @机器人 前缀处理
        import re

        query = re.sub(r"@\S+\s*", "", text).strip()
        if not query:
            return DingtalkMarkdownResponse(
                markdown={
                    "title": "知识库问答",
                    "text": f"### 🤖 {sender_nick}\n\n请问您想问什么？",
                }
            )

        # 4. 调知识库问答
        try:
            sender_id = int(payload.senderId or 0)
        except (ValueError, TypeError):
            sender_id = 0

        result = await run_knowledge_query(
            app=app.state.knowledge_app,
            user_id=sender_id,
            query=query,
            source="dingtalk",
        )

        # 5. 构造 Markdown 回复
        md_lines = [
            f"### 🤖 {sender_nick} 的答案",
            "",
            result["answer"],
            "",
            "---",
            f"**意图分类**：{result['intent']}",
            f"**响应耗时**：{result['duration_ms']} ms",
        ]
        if result["cited_doc_ids"]:
            md_lines.append(f"**引用文档**：{len(result['cited_doc_ids'])} 篇")

        return DingtalkMarkdownResponse(
            markdown={"title": "知识库问答", "text": "\n".join(md_lines)}
        )
    except Exception as e:
        logger.exception("[DingtalkBot] 处理失败: %s", e)
        return DingtalkMarkdownResponse(
            markdown={
                "title": "知识库问答",
                "text": f"抱歉，答案生成失败：{e}",
            }
        )


# ============================================================
# 飞书机器人 Webhook（占位，与钉钉对齐）
# ============================================================
@app.post("/kb/bot/feishu")
async def feishu_webhook(payload: dict[str, Any]):
    """飞书机器人消息回调（占位实现）。"""
    logger.info("[FeishuBot] 收到回调")
    # TODO: 接入飞书事件订阅 + 签名校验
    return {"status": "received", "ts": datetime.now().isoformat()}


# ============================================================
# 人工审批
# ============================================================
@app.post("/kb/review/decide")
async def review_decide(req: ReviewDecideRequest):
    """提交审批决策（与 Java 端 ReviewApiController.decide 同构）。"""
    logger.info(
        "[ReviewAPI] review_id=%s decision=%s approver=%s",
        req.review_id,
        req.decision,
        req.approver,
    )
    await app.state.review_service.submit_decision(
        review_id=req.review_id,
        decision=req.decision,
        approver=req.approver,
        comment=req.comment,
    )
    return {"status": "submitted"}


@app.post("/kb/review/pending")
async def review_pending():
    """查询待审批列表。"""
    items = await app.state.review_service.list_pending()
    return {"items": items, "total": len(items)}


# ============================================================
# 文档同步（内部接口）
# ============================================================
@app.post("/internal/kb/sync/full")
async def trigger_full_sync():
    """触发全量同步（通常由定时任务自动调用）。"""
    # TODO: 装配所有 DocumentSource 后启用
    return {"status": "scheduled", "ts": datetime.now().isoformat()}


@app.post("/internal/kb/sync/incremental")
async def trigger_incremental_sync(source: str, since: datetime):
    """触发增量同步。"""
    return {"status": "scheduled", "source": source, "since": since.isoformat()}


# ============================================================
# 健康检查
# ============================================================
@app.get("/health")
async def health():
    return {
        "status": "ok",
        "version": app.version,
        "features": ["langgraph", "react", "plan_execute", "tools", "context_management"],
    }


# ============================================================
# ★ v2 Agentic API 端点
# ============================================================
class AgentRequest(BaseModel):
    user_id: int
    query: str
    thread_id: str | None = None
    chat_history: list[dict[str, Any]] | None = None
    max_steps: int | None = None


class AgentResponse(BaseModel):
    final_answer: str
    history: list[dict[str, Any]]
    visited_actions: list[str]
    success: bool
    total_steps: int
    duration_ms: int
    agent_mode: str


class ToolCallRequest(BaseModel):
    name: str
    arguments: dict[str, Any] | None = None
    timeout: int | None = None


@app.post("/agent/react", response_model=AgentResponse)
async def agent_react(req: AgentRequest):
    """ReAct 范式问答（Thought → Action → Observation 循环）。"""
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="query 不能为空")

    # 注入短期记忆
    history = req.chat_history or []
    if req.thread_id:
        st = await _safe_get_recent(req.thread_id)
        history.extend(st)

    try:
        result = await run_react(
            query=req.query,
            llm=app.state.llm,
            registry=app.state.tool_registry,
            history=history,
            max_steps=req.max_steps or app.state.settings.react_max_steps,
            loop_threshold=app.state.settings.react_loop_threshold,
        )
        # 写入短期记忆
        if req.thread_id:
            await _safe_append(req.thread_id, {"role": "user", "content": req.query})
            await _safe_append(
                req.thread_id,
                {"role": "assistant", "content": result["final_answer"]},
            )
        return AgentResponse(
            final_answer=result["final_answer"],
            history=result["history"],
            visited_actions=result["visited_actions"],
            success=result["success"],
            total_steps=result["total_steps"],
            duration_ms=result["duration_ms"],
            agent_mode="react",
        )
    except Exception as e:
        logger.exception("[/agent/react] 失败: %s", e)
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/agent/plan", response_model=AgentResponse)
async def agent_plan(req: AgentRequest):
    """Plan-Execute 范式问答（Planner → Executor → Replanner）。"""
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="query 不能为空")

    history = req.chat_history or []
    if req.thread_id:
        st = await _safe_get_recent(req.thread_id)
        history.extend(st)

    try:
        result = await run_plan_execute(
            query=req.query,
            llm=app.state.llm,
            registry=app.state.tool_registry,
            history=history,
            max_steps=app.state.settings.plan_max_steps,
            replan_interval=app.state.settings.plan_replan_interval,
        )
        if req.thread_id:
            await _safe_append(req.thread_id, {"role": "user", "content": req.query})
            await _safe_append(
                req.thread_id,
                {"role": "assistant", "content": result["final_answer"]},
            )
        return AgentResponse(
            final_answer=result["final_answer"],
            history=result["history"],
            visited_actions=result["visited_actions"],
            success=result["success"],
            total_steps=result["total_steps"],
            duration_ms=result["duration_ms"],
            agent_mode="plan_execute",
        )
    except Exception as e:
        logger.exception("[/agent/plan] 失败: %s", e)
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/agent/react/stream")
async def agent_react_stream(query: str, max_steps: int = 6):
    """ReAct 流式响应（SSE）。"""

    async def event_generator():
        try:
            async for step in stream_react(
                query=query,
                llm=app.state.llm,
                registry=app.state.tool_registry,
                max_steps=max_steps,
            ):
                yield f"data: {json.dumps(step, ensure_ascii=False, default=str)}\n\n"
            yield "data: [DONE]\n\n"
        except Exception as e:
            yield f"data: {json.dumps({'error': str(e)}, ensure_ascii=False)}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")


@app.post("/agent/tools/call")
async def agent_tools_call(req: ToolCallRequest):
    """单 Tool 调试入口。"""
    try:
        result = await app.state.tool_registry.execute(req.name, req.arguments, req.timeout)
        return result
    except Exception as e:
        logger.exception("[/agent/tools/call] 失败: %s", e)
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/agent/tools/list")
async def agent_tools_list():
    """列出所有已注册 Tool 的 schema。"""
    return {
        "tools": app.state.tool_registry.list_schemas(),
        "names": app.state.tool_registry.names(),
        "count": len(app.state.tool_registry.names()),
    }


@app.post("/agent/tools/reload")
async def agent_tools_reload(path: str):
    """从 JSON/YAML 热加载 Tool 元数据。"""
    try:
        loaded = app.state.tool_registry.hot_reload(path)
        return {"loaded": loaded, "path": path}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.get("/agent/state/{thread_id}")
async def agent_state(thread_id: str):
    """查询会话的上下文状态（短期 + 长期记忆 + token 估算）。"""
    st = await _safe_get_recent(thread_id)
    # 估算 token 数（粗略：每条消息 50 tokens）
    est_tokens = len(st) * 50
    return {
        "thread_id": thread_id,
        "short_term_count": len(st),
        "estimated_tokens": est_tokens,
        "window_max_tokens": app.state.token_window.max_tokens if app.state.token_window else 4000,
        "recent_messages": st[-5:],  # 最近 5 条
        "memory_available": app.state.short_term is not None,
    }


@app.get("/agent/demo")
async def agent_demo():
    """返回前端 HTML 演示页面。"""
    static_path = Path(__file__).parent.parent.parent / "static" / "agent_demo.html"
    if not static_path.exists():
        raise HTTPException(status_code=404, detail="Demo 页面不存在")
    return FileResponse(static_path, media_type="text/html")


# ============================================================
# ★ v3 统一 Chat 端点（自动路由）
# ============================================================
def _auto_route_agent(query: str, has_tools: bool = True) -> str:
    """根据 query 关键词 + 长度自动选择 Agent 范式。

    路由策略（与 LangGraph Router 一致）：
    - 含 "步骤/首先/然后/再/最后" 且长度 > 50 → plan_execute（多步任务）
    - 含 "帮我/规划/执行/分析/对比/计算" → react（单步工具调用）
    - 其他 → kb_rag（默认走知识库 RAG）
    """
    if not has_tools:
        return "kb_rag"

    agentic_keywords = ("帮我", "规划", "执行", "分析", "对比", "计算")
    if any(kw in query for kw in agentic_keywords):
        # 进一步判断：复杂任务（多步）走 plan_execute
        # 中文 1 字 ≈ 1~2 字符，阈值 20 字符 ≈ 12 个汉字已足够识别多步任务
        plan_signals = ("步骤", "首先", "然后", "再", "最后", "接着", "之后", "依次")
        multi_step = (
            len(query) >= 20 and any(s in query for s in plan_signals)
        ) or (
            len(query) >= 30  # 较长查询自动视为多步
        )
        if multi_step:
            return "plan_execute"
        return "react"

    # 检查是否看起来像需要工具的查询（数字 / 算式 / 天气 / 时间等）
    # 注意：不放裸算符（+ - * /），否则 "eol-knowledge-agent" 这种含 - 的名字会被误判
    tool_signals = (
        "多少", "几度", "天气", "时间", "几点", "哪一天",
        "几月", "几号", "计算", "算一下", "汇率", "换算",
    )
    if any(s in query for s in tool_signals):
        return "react"

    # 兜底：含纯数字 + 算符（如 "365 * 24"）走 react
    import re as _re
    if _re.search(r"\d+\s*[+\-*/×÷]\s*\d+", query):
        return "react"

    return "kb_rag"


async def _safe_get_recent(thread_id: str) -> list[dict[str, Any]]:
    """★ 安全读短期记忆（Redis 不可用时返回空）。"""
    if app.state.short_term is None:
        return []
    try:
        return await app.state.short_term.get_recent(thread_id)
    except Exception as e:
        logger.warning("[Memory] short_term.get_recent 失败：%s", e)
        return []


async def _safe_append(thread_id: str, msg: dict[str, Any]) -> None:
    """★ 安全写短期记忆。"""
    if app.state.short_term is None:
        return
    try:
        await app.state.short_term.append(thread_id, msg)
    except Exception as e:
        logger.warning("[Memory] short_term.append 失败：%s", e)


class UnifiedChatRequest(BaseModel):
    """统一 Chat 入参（前端单一聊天框用）。"""

    user_id: int = 1
    query: str
    thread_id: str | None = None
    chat_history: list[dict[str, Any]] | None = None
    # 手动覆盖（可选）：force 强制路由到指定模式
    force_mode: str | None = None  # kb_rag / react / plan_execute


class UnifiedChatResponse(BaseModel):
    """统一 Chat 出参。"""

    final_answer: str
    agent_mode: str  # 实际路由到的模式
    history: list[dict[str, Any]] = []
    visited_actions: list[str] = []
    success: bool = True
    total_steps: int = 0
    duration_ms: int = 0
    intent: str = ""


@app.post("/agent/chat", response_model=UnifiedChatResponse)
async def agent_chat(req: UnifiedChatRequest):
    """★ v3 统一 Chat 端点：后端 Router 自动选择范式。

    流程：
    1. 根据 query 关键词 + 长度自动路由（kb_rag / react / plan_execute）
    2. 注入短期记忆（如有 thread_id）
    3. 调对应 Agent 执行
    4. 写回短期记忆
    5. 返回统一格式响应
    """
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="query 不能为空")

    # 1. 自动路由
    agent_mode = req.force_mode or _auto_route_agent(
        req.query,
        has_tools=len(app.state.tool_registry.names()) > 0,
    )

    # 2. 注入短期记忆
    history = req.chat_history or []
    if req.thread_id:
        st = await _safe_get_recent(req.thread_id)
        history.extend(st)

    started = time.time()

    try:
        if agent_mode == "react":
            result = await run_react(
                query=req.query,
                llm=app.state.llm,
                registry=app.state.tool_registry,
                history=history,
                max_steps=app.state.settings.react_max_steps,
                loop_threshold=app.state.settings.react_loop_threshold,
            )
            response = UnifiedChatResponse(
                final_answer=result["final_answer"] or "",
                agent_mode="react",
                history=result.get("history", []),
                visited_actions=result.get("visited_actions", []),
                success=result.get("success", False),
                total_steps=result.get("total_steps", 0),
                duration_ms=result.get("duration_ms", 0),
            )
        elif agent_mode == "plan_execute":
            result = await run_plan_execute(
                query=req.query,
                llm=app.state.llm,
                registry=app.state.tool_registry,
                history=history,
                max_steps=app.state.settings.plan_max_steps,
                replan_interval=app.state.settings.plan_replan_interval,
            )
            response = UnifiedChatResponse(
                final_answer=result["final_answer"] or "",
                agent_mode="plan_execute",
                history=result.get("history", []),
                visited_actions=result.get("visited_actions", []),
                success=result.get("success", False),
                total_steps=result.get("total_steps", 0),
                duration_ms=result.get("duration_ms", 0),
            )
        else:
            # kb_rag: 走原有 LangGraph 状态机（演示模式 knowledge_app=None 时降级）
            if app.state.knowledge_app is None:
                response = UnifiedChatResponse(
                    final_answer="[演示模式] LangGraph 状态机未启动（Milvus/ES/Redis 缺失），仅 ReAct / Plan-Execute 可用。请改用含「帮我/计算/规划」关键词的问题。",
                    agent_mode="kb_rag",
                    history=[],
                    visited_actions=[],
                    success=False,
                    total_steps=0,
                    duration_ms=0,
                    intent="unavailable",
                )
            else:
                result = await run_knowledge_query(
                    app=app.state.knowledge_app,
                    user_id=req.user_id,
                    query=req.query,
                    chat_history=history,
                    thread_id=req.thread_id,
                )
                response = UnifiedChatResponse(
                    final_answer=result.get("answer", ""),
                    agent_mode="kb_rag",
                    history=[],
                    visited_actions=[],
                    success=True,
                    total_steps=0,
                    duration_ms=result.get("duration_ms", 0),
                    intent=result.get("intent", ""),
                )

        # 3. 写回短期记忆
        if req.thread_id:
            await _safe_append(req.thread_id, {"role": "user", "content": req.query})
            await _safe_append(
                req.thread_id,
                {"role": "assistant", "content": response.final_answer},
            )

        return response
    except Exception as e:
        logger.exception("[/agent/chat] 失败 agent_mode=%s: %s", agent_mode, e)
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================
# ★ v3 自定义 Tool 管理端点
# ============================================================

# 内存中保存用户自定义 Tool 的源码（用于 unregister 时还原）
# 结构：{tool_name: {"source": str, "description": str, "parameters": list, "registered_at": float}}
_CUSTOM_TOOL_REGISTRY: dict[str, dict[str, Any]] = {}


class CustomToolRequest(BaseModel):
    """自定义 Tool 注册请求。"""

    name: str = Field(..., min_length=2, max_length=64, description="Tool 名称（英文/数字/下划线）")
    description: str = Field(..., min_length=2, max_length=500, description="工具功能描述")
    code: str = Field(..., min_length=10, description="Python 源码（必须含一个 async def 函数）")


@app.post("/agent/tools/custom")
async def agent_tools_custom_register(req: CustomToolRequest):
    """★ 注册用户自定义 Tool。

    流程：
    1. AST 静态校验（拒绝危险代码：import os、exec、eval、socket 等）
    2. 编译为受限 globals
    3. 注册到 ToolRegistry
    4. 保存源码用于 unregister

    Returns:
        {"ok": True, "name": "...", "parameters": [...], "description": "..."}
    """
    import time
    import re as _re

    # 名称校验
    if not _re.match(r"^[a-zA-Z_][a-zA-Z0-9_]*$", req.name):
        raise HTTPException(
            status_code=400,
            detail="Tool 名称必须以字母/下划线开头，只能含字母、数字、下划线",
        )

    # 1. AST 静态校验
    try:
        meta = validate_source(req.code)
    except ToolASTValidationError as e:
        raise HTTPException(status_code=400, detail=f"代码安全校验未通过：{e}")

    # 校验函数名与 name 一致（必须，ToolRegistry 按 name 索引）
    if meta["function_name"] != req.name:
        raise HTTPException(
            status_code=400,
            detail=f"代码中函数名必须为 {req.name!r}，当前为 {meta['function_name']!r}",
        )

    # 2. 构造异步包装函数（注入受限 exec）
    async def _user_tool_wrapper(**kwargs: Any) -> Any:
        return await execute_user_tool(req.code, kwargs, timeout_seconds=10.0)

    # 3. 构造参数 JSON Schema
    properties = {p["name"]: {"type": p["type"], "description": f"参数 {p['name']}"} for p in meta["parameters"]}
    required = [p["name"] for p in meta["parameters"] if p["required"]]
    parameters_schema = {"type": "object", "properties": properties, "required": required}

    # 4. 注册到 ToolRegistry
    from eol_kb.tools.base import FunctionTool

    tool = FunctionTool(
        name=req.name,
        description=meta["description"] or req.description,
        parameters=parameters_schema,
        func=_user_tool_wrapper,
    )

    # 如果已存在同名 Tool，先 unregister（覆盖语义）
    if app.state.tool_registry.has(req.name):
        app.state.tool_registry._tools.pop(req.name, None)
        logger.warning("[CustomTool] 覆盖已存在的 Tool: %s", req.name)

    app.state.tool_registry.register(tool)

    # 5. 保存源码 + 元信息
    _CUSTOM_TOOL_REGISTRY[req.name] = {
        "source": req.code,
        "description": meta["description"] or req.description,
        "parameters": meta["parameters"],
        "registered_at": time.time(),
    }

    logger.info("[CustomTool] 注册成功: %s (参数 %d 个)", req.name, len(meta["parameters"]))
    return {
        "ok": True,
        "name": req.name,
        "description": meta["description"] or req.description,
        "parameters": meta["parameters"],
        "source": req.code,
        "total_tools": len(app.state.tool_registry.names()),
    }


@app.delete("/agent/tools/custom/{tool_name}")
async def agent_tools_custom_delete(tool_name: str):
    """★ 注销用户自定义 Tool（仅自定义可删，内置 11 个不可删）。"""
    if tool_name not in _CUSTOM_TOOL_REGISTRY:
        raise HTTPException(
            status_code=404,
            detail=f"Tool {tool_name!r} 不是自定义 Tool 或不存在",
        )
    if not app.state.tool_registry.has(tool_name):
        raise HTTPException(status_code=404, detail=f"Tool {tool_name!r} 未在 Registry 中")

    app.state.tool_registry._tools.pop(tool_name, None)
    _CUSTOM_TOOL_REGISTRY.pop(tool_name, None)

    logger.info("[CustomTool] 注销成功: %s", tool_name)
    return {
        "ok": True,
        "name": tool_name,
        "total_tools": len(app.state.tool_registry.names()),
    }


@app.get("/agent/tools/custom")
async def agent_tools_custom_list():
    """★ 列出所有自定义 Tool（区别于内置 Tool）。"""
    return {
        "custom_tools": list(_CUSTOM_TOOL_REGISTRY.keys()),
        "count": len(_CUSTOM_TOOL_REGISTRY),
        "details": _CUSTOM_TOOL_REGISTRY,
        "built_in_tools": [n for n in app.state.tool_registry.names() if n not in _CUSTOM_TOOL_REGISTRY],
    }


@app.post("/agent/tools/preview")
async def agent_tools_preview(req: CustomToolRequest):
    """★ 预览/校验用户代码（不真正注册，仅返回 AST 分析结果）。"""
    try:
        meta = validate_source(req.code)
        return {
            "ok": True,
            "function_name": meta["function_name"],
            "description": meta["description"],
            "parameters": meta["parameters"],
            "estimated_lines": len(req.code.splitlines()),
        }
    except ToolASTValidationError as e:
        return {"ok": False, "error": str(e)}


# ============================================================
# ★ v4 KB 管理端点（豆包风格前端用）
# ============================================================

@app.post("/kb/list", response_model=list[KbInfo])
async def kb_list_endpoint():
    """列出全部知识库（按 updated_at 倒序）。"""
    return app.state.kb_repo.list_kbs()


@app.post("/kb/create", response_model=KbInfo)
async def kb_create_endpoint(req: KbCreateRequest):
    """创建知识库。"""
    try:
        kb = app.state.kb_repo.create_kb(name=req.name, description=req.description)
        return kb
    except Exception as e:
        logger.exception("[/kb/create] 失败: %s", e)
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/kb/{kb_id}/documents", response_model=list[DocumentInfo])
async def kb_documents_endpoint(kb_id: str):
    """列出指定 KB 下的所有文档元数据。"""
    kb = app.state.kb_repo.get_kb(kb_id)
    if not kb:
        raise HTTPException(status_code=404, detail=f"KB 不存在: {kb_id}")
    return app.state.kb_repo.list_documents(kb_id)


@app.post("/kb/{kb_id}/delete")
async def kb_delete_endpoint(kb_id: str):
    """删除 KB（级联删除 ES 中的实体和文档，v5 起单 ES 索引）。"""
    if kb_id == "default":
        raise HTTPException(status_code=400, detail="默认 KB 不可删除")
    repo = app.state.kb_repo
    kb = repo.get_kb(kb_id)
    if not kb:
        raise HTTPException(status_code=404, detail=f"KB 不存在: {kb_id}")
    # 1. 收集 doc_id
    doc_ids = [d.doc_id for d in repo.list_documents(kb_id)]
    deleted_docs = 0
    deleted_chunks = 0
    # 2. ES 级联（v5：单一索引含 BM25 + dense_vector，一次 delete_by_query 同时清两路）
    vector_store = app.state.vector_store
    if vector_store:
        try:
            deleted_chunks += vector_store.delete_by_kb_id(kb_id)
        except Exception as e:
            logger.warning("[/kb/delete] ES 级联删除失败: %s", e)
    # 3. 删文档元数据
    for did in doc_ids:
        repo.delete_document(did)
        deleted_docs += 1
    # 4. 删 KB 本身
    repo.delete_kb(kb_id)
    logger.info(
        "[/kb/delete] 删除 KB %s，docs=%d chunks=%d",
        kb_id,
        deleted_docs,
        deleted_chunks,
    )
    return {"ok": True, "kb_id": kb_id, "deleted_docs": deleted_docs, "deleted_chunks": deleted_chunks}


@app.post("/kb/{kb_id}/documents/{doc_id}/delete")
async def kb_document_delete_endpoint(kb_id: str, doc_id: int):
    """删除 KB 下的某个文档（级联 ES）。"""
    repo = app.state.kb_repo
    doc = repo.get_document(doc_id)
    if not doc or doc.kb_id != kb_id:
        raise HTTPException(status_code=404, detail=f"文档不存在: kb_id={kb_id} doc_id={doc_id}")
    # 1. ES 级联
    vector_store = app.state.vector_store
    if vector_store:
        try:
            vector_store.delete_by_doc_id(doc_id)
        except Exception as e:
            logger.warning("[/kb/doc/delete] ES 失败: %s", e)
    # 2. 删元数据
    repo.delete_document(doc_id)
    return {"ok": True, "kb_id": kb_id, "doc_id": doc_id}


@app.post("/kb/upload", response_model=UploadResponse)
async def kb_upload_endpoint(
    file: UploadFile = File(...),
    kb_id: str = Form("default"),
    user_id: int = Form(1),
):
    """上传文件到指定 KB（multipart/form-data）。

    流程：MIME 嗅探 → 选 Parser → DocumentSyncService.ingest_document → 入库
    """
    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="空文件")
    settings = app.state.settings
    if len(content) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(
            status_code=413,
            detail=f"文件超过 {settings.max_upload_mb}MB 上限",
        )
    try:
        result = await app.state.upload_service.upload(
            file_bytes=content,
            filename=file.filename or "untitled",
            content_type=file.content_type,
            kb_id=kb_id,
            user_id=user_id,
        )
        if not result.ok:
            raise HTTPException(status_code=400, detail=result.error)
        return result
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("[/kb/upload] 失败: %s", e)
        raise HTTPException(status_code=500, detail=str(e))


# ============================================================
# ★ v4 token 级 SSE 流式 Chat 端点（豆包风格前端用）
# ============================================================
class ChatStreamRequest(BaseModel):
    """流式 Chat 入参。"""

    user_id: int = 1
    query: str
    thread_id: str | None = None
    chat_history: list[dict[str, Any]] | None = None
    force_mode: str | None = None  # kb_rag / react / plan_execute
    kb_id: str | None = None


@app.post("/agent/chat/stream")
async def agent_chat_stream_endpoint(req: ChatStreamRequest):
    """★ v4 token 级 SSE 流式 Chat。

    行为：
    - kb_rag 模式：retriever 同步完成后，llm.astream() token 级输出
    - react / plan_execute 模式：先 yield step，最后把 final_answer 按字符输出

    SSE 帧：
      event: meta  → {"agent_mode":"kb_rag","cited_doc_ids":[...]}
      event: token → {"token":"..."}
      event: step  → AgentStep dict (react/plan_execute)
      event: error → {"error":"..."}
      event: done  → {"agent_mode":"...","total_chars":N}
    """
    if not req.query.strip():
        raise HTTPException(status_code=400, detail="query 不能为空")

    # 自动路由
    agent_mode = req.force_mode or _auto_route_agent(
        req.query,
        has_tools=len(app.state.tool_registry.names()) > 0,
    )
    settings = app.state.settings

    # 短期记忆
    if req.thread_id:
        await _safe_append(req.thread_id, {"role": "user", "content": req.query})

    async def event_generator():
        try:
            if agent_mode == "kb_rag":
                # ★ 走 LangGraph 状态机（kb_id 透传）
                if app.state.knowledge_app is None:
                    yield _sse_event_bytes(
                        "error",
                        {"error": "LangGraph 未启动，无法 kb_rag 问答"},
                    )
                    return
                result = await run_knowledge_query(
                    app=app.state.knowledge_app,
                    user_id=req.user_id,
                    query=req.query,
                    chat_history=req.chat_history,
                    thread_id=req.thread_id,
                    kb_id=req.kb_id,
                )
                # 把整段答案按字符切成 token 帧（粗略模拟流式，保证前端一致体验）
                answer = result.get("answer", "") or ""
                cited = result.get("cited_doc_ids", []) or []
                yield _sse_event_bytes(
                    "meta",
                    {"agent_mode": "kb_rag", "cited_doc_ids": cited},
                )
                # 按词组切分（避免一次性 yield 整个字符串）
                import re as _re

                tokens = _re.findall(r"\s*\S+\s*", answer)
                if not tokens:
                    tokens = [answer]
                for tk in tokens:
                    yield _sse_event_bytes("token", {"token": tk})
                yield _sse_event_bytes(
                    "done",
                    {"agent_mode": "kb_rag", "cited_doc_ids": cited, "total_chars": len(answer)},
                )
                if req.thread_id:
                    await _safe_append(
                        req.thread_id,
                        {"role": "assistant", "content": answer},
                    )
            elif agent_mode == "react":
                if req.thread_id:
                    history = await _safe_get_recent(req.thread_id)
                else:
                    history = req.chat_history or []
                # 走 stream_react
                final_answer = ""
                async def step_iter():
                    nonlocal final_answer
                    async for step in stream_react(
                        query=req.query,
                        llm=app.state.llm,
                        registry=app.state.tool_registry,
                        max_steps=settings.react_max_steps,
                    ):
                        yield step
                    # stream_react 不直接给 final_answer；这里用 run_react 兜底
                    res = await run_react(
                        query=req.query,
                        llm=app.state.llm,
                        registry=app.state.tool_registry,
                        history=history,
                        max_steps=settings.react_max_steps,
                        loop_threshold=settings.react_loop_threshold,
                    )
                    final_answer = res.get("final_answer", "")

                async for frame in stream_react_compat(
                    step_iter(),
                    final_answer="",  # 已在 step_iter 内处理
                    agent_mode="react",
                ):
                    yield frame
            else:  # plan_execute / 兜底
                yield _sse_event_bytes(
                    "meta",
                    {"agent_mode": agent_mode, "cited_doc_ids": []},
                )
                if req.thread_id:
                    history = await _safe_get_recent(req.thread_id)
                else:
                    history = req.chat_history or []
                result = await run_plan_execute(
                    query=req.query,
                    llm=app.state.llm,
                    registry=app.state.tool_registry,
                    history=history,
                    max_steps=settings.plan_max_steps,
                    replan_interval=settings.plan_replan_interval,
                )
                answer = result.get("final_answer", "") or ""
                import re as _re

                tokens = _re.findall(r"\s*\S+\s*", answer)
                if not tokens:
                    tokens = [answer]
                for tk in tokens:
                    yield _sse_event_bytes("token", {"token": tk})
                yield _sse_event_bytes(
                    "done",
                    {"agent_mode": agent_mode, "cited_doc_ids": [], "total_chars": len(answer)},
                )
                if req.thread_id:
                    await _safe_append(
                        req.thread_id,
                        {"role": "assistant", "content": answer},
                    )
        except Exception as e:
            logger.exception("[/agent/chat/stream] 失败: %s", e)
            yield _sse_event_bytes("error", {"error": str(e)})

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


def _sse_event_bytes(event: str, data: Any) -> bytes:
    """快速构造一个 SSE 帧。"""
    if isinstance(data, (dict, list)):
        payload = json.dumps(data, ensure_ascii=False, default=str)
    else:
        payload = str(data)
    return f"event: {event}\ndata: {payload}\n\n".encode("utf-8")


# ============================================================
# ★ v4 SPA 静态托管
# ============================================================
def _mount_spa(app_instance: FastAPI) -> None:
    """挂载前端构建产物（python/web/dist/）到根路径。"""
    try:
        settings = app_instance.state.settings
    except Exception:
        # lifespan 未启动（直接 import 时），跳过挂载
        logger.info("[SPA] 跳过挂载（lifespan 未启动）")
        return
    if not settings.enable_spa:
        return
    base_dir = os.path.dirname(os.path.abspath(__file__))
    # python/src/eol_kb/main.py → python/web/dist/
    candidate_paths = [
        os.path.normpath(os.path.join(base_dir, "..", "..", settings.web_dist_path)),
        os.path.normpath(os.path.join(base_dir, "..", "..", "..", "web", "dist")),
        os.path.normpath(os.path.join(base_dir, "..", "..", "..", "static", "web", "dist")),
    ]
    for dist_dir in candidate_paths:
        if os.path.isdir(dist_dir):
            logger.info("[SPA] 挂载静态目录: %s", dist_dir)
            app_instance.mount(
                "/",
                StaticFiles(directory=dist_dir, html=True),
                name="spa",
            )
            return
    logger.info("[SPA] 未找到 dist 目录（候选: %s），保留旧版 /agent/demo 调试页", candidate_paths)


# 在所有 API 路由注册完成后再挂载 SPA（避免 / 覆盖 /agent 等）
_mount_spa(app)
