"""Grader 节点 · 相关性评分。

Java 对照：java/src/main/java/net/acabridge/kb/graph/nodes/GraderNode.java
"""
from __future__ import annotations

import logging
from typing import Any

from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI

from eol_kb.graph.state import KnowledgeState

logger = logging.getLogger(__name__)


class GraderNode:
    """相关性评分节点（LLM-as-Judge）。

    职责：对每个召回文档打相关性分（0-1），剔除 avg_score < 0.3 的文档。
    """

    PROMPT_TEMPLATE = """你是文档相关性评分器。判断文档与问题的相关性，返回 0-1 的分数。

问题：{query}
文档：{doc}

只返回数字（如 0.85），不要其他内容。"""

    def __init__(self, llm: ChatOpenAI | None = None):
        self.llm = llm or ChatOpenAI(model="qwen-plus", temperature=0)

    async def __call__(self, state: KnowledgeState) -> dict[str, Any]:
        query = state.get("query", "")
        filtered_docs = state.get("filtered_docs", []) or []

        if not filtered_docs:
            return {"graded_docs": [], "avg_relevance_score": 0.0}

        graded = []
        total_score = 0.0

        for doc in filtered_docs:
            content = doc.get("content", "")
            prompt = self.PROMPT_TEMPLATE.format(query=query, doc=content)
            try:
                result = await self.llm.ainvoke([HumanMessage(content=prompt)])
                score = self._parse_score(result.content)
            except Exception as e:
                logger.warning("[GraderNode] 单篇评分失败: %s", e)
                score = 0.5

            doc["relevanceScore"] = score
            graded.append(doc)
            total_score += score

        avg_score = total_score / len(graded)
        logger.debug("[GraderNode] 评分完成 %d 篇，平均分 %.2f", len(graded), avg_score)
        return {
            "graded_docs": graded,
            "avg_relevance_score": avg_score,
        }

    @staticmethod
    def _parse_score(text: str) -> float:
        import re
        try:
            match = re.search(r"0?\.\d+|\d+\.\d+|\d+", text)
            if match:
                score = float(match.group())
                return max(0.0, min(1.0, score))
        except Exception:
            pass
        return 0.5