"""Token 级 SSE 流式响应辅助。

★ v4 新增：基于 ChatOpenAI.astream() 逐 token 输出。
- 适用场景：kb_rag 模式的 WriterNode
- react / plan_execute 模式：复用现有 stream_react() 的 step 流

SSE 帧格式：
  event: meta\ndata: {"agent_mode":"kb_rag","cited_doc_ids":[...]}\n\n
  event: token\ndata: {"token":"..."}\n\n
  event: done\ndata: [DONE]\n\n
"""
from __future__ import annotations

import asyncio
import json
import logging
import time
from typing import Any, AsyncIterator

from langchain_openai import ChatOpenAI

logger = logging.getLogger(__name__)


def _sse_event(event: str, data: Any) -> bytes:
    """构造一个 SSE 事件（带 utf-8 编码 + 双换行结尾）。"""
    if isinstance(data, (dict, list)):
        payload = json.dumps(data, ensure_ascii=False, default=str)
    else:
        payload = str(data)
    return f"event: {event}\ndata: {payload}\n\n".encode("utf-8")


async def stream_kb_rag_tokens(
    llm: ChatOpenAI,
    messages: list[Any],
    agent_mode: str = "kb_rag",
    cited_doc_ids: list[int] | None = None,
    interval: float = 0.0,
) -> AsyncIterator[bytes]:
    """★ v4: kb_rag 模式的 token 级流式输出。

    Args:
        llm: ChatOpenAI 实例
        messages: 拼好的 prompt messages
        agent_mode: 路由模式（kb_rag）
        cited_doc_ids: 引用文档 ID 列表（meta 帧携带）
        interval: 每 token 间延时（演示用，0 表示不延时）

    Yields:
        bytes: SSE 帧
    """
    # 1. meta 帧
    yield _sse_event(
        "meta",
        {
            "agent_mode": agent_mode,
            "cited_doc_ids": cited_doc_ids or [],
            "ts": int(time.time() * 1000),
        },
    )

    # 2. token 级流式
    full_text = ""
    try:
        async for chunk in llm.astream(messages):
            # AIMessageChunk.content 是 str
            piece = chunk.content if hasattr(chunk, "content") else str(chunk)
            if piece:
                full_text += piece
                yield _sse_event("token", {"token": piece})
                if interval > 0:
                    await asyncio.sleep(interval)
    except Exception as e:
        logger.exception("[streaming] llm.astream 失败: %s", e)
        yield _sse_event("error", {"error": str(e)})
        return

    # 3. done 帧
    yield _sse_event(
        "done",
        {
            "agent_mode": agent_mode,
            "cited_doc_ids": cited_doc_ids or [],
            "total_chars": len(full_text),
            "ts": int(time.time() * 1000),
        },
    )


async def stream_react_compat(
    step_iterator: AsyncIterator[dict[str, Any]],
    final_answer: str,
    agent_mode: str = "react",
    cited_doc_ids: list[int] | None = None,
) -> AsyncIterator[bytes]:
    """兼容模式：把 react/plan_execute 的 step 流 + 最终答案包装成 SSE 帧。

    Args:
        step_iterator: stream_react() 的 AgentStep 异步迭代器
        final_answer: 最终答案（同步模式下用）
        agent_mode: react / plan_execute
        cited_doc_ids: 引用
    """
    yield _sse_event(
        "meta",
        {
            "agent_mode": agent_mode,
            "cited_doc_ids": cited_doc_ids or [],
            "ts": int(time.time() * 1000),
        },
    )

    try:
        async for step in step_iterator:
            yield _sse_event("step", step)
    except Exception as e:
        logger.exception("[streaming] react step 流失败: %s", e)
        yield _sse_event("error", {"error": str(e)})
        return

    # 最终答案按字符切分（粗略模拟流式）
    if final_answer:
        for ch in final_answer:
            yield _sse_event("token", {"token": ch})

    yield _sse_event(
        "done",
        {
            "agent_mode": agent_mode,
            "cited_doc_ids": cited_doc_ids or [],
            "total_chars": len(final_answer or ""),
            "ts": int(time.time() * 1000),
        },
    )