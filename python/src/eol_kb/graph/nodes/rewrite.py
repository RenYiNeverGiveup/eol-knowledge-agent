"""Rewrite 节点 · Query 改写。

Java 对照：java/src/main/java/net/acabridge/kb/graph/nodes/RewriteNode.java
"""
from __future__ import annotations

import logging
from typing import Any

from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI

from eol_kb.graph.state import KnowledgeState

logger = logging.getLogger(__name__)


class RewriteNode:
    """Query 改写节点（最多 3 次防止死循环）"""

    PROMPT_TEMPLATE = """你是 Query 改写助手。原问题检索效果不佳，请改写为更清晰、更可能命中知识库的问题。

原问题：{query}
历史重写：{prev}

只返回改写后的问题，不要其他内容。"""

    MAX_COUNT = 3

    def __init__(self, llm: ChatOpenAI | None = None):
        self.llm = llm or ChatOpenAI(model="qwen-plus", temperature=0)

    async def __call__(self, state: KnowledgeState) -> dict[str, Any]:
        original = state.get("query", "")
        prev = state.get("rewritten_query", "") or ""
        count = state.get("rewrite_count", 0) or 0

        if count >= self.MAX_COUNT:
            logger.warning("[RewriteNode] 重写次数超限 (%d), 跳过", count)
            return {"rewritten_query": prev or original}

        prompt = self.PROMPT_TEMPLATE.format(query=original, prev=prev)
        try:
            result = await self.llm.ainvoke([HumanMessage(content=prompt)])
            rewritten = result.content.strip()
            logger.debug("[RewriteNode] 第 %d 次: '%s' → '%s'", count + 1, original, rewritten)
            return {
                "rewritten_query": rewritten,
                "rewrite_count": count + 1,
            }
        except Exception as e:
            logger.error("[RewriteNode] 改写失败: %s", e)
            return {
                "rewritten_query": original,
                "rewrite_count": count + 1,
            }