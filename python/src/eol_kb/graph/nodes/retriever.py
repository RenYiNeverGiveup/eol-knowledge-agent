"""Retriever 节点 · RAG 三阶段召回。

Java 对照：java/src/main/java/net/acabridge/kb/graph/nodes/RetrieverNode.java
"""
from __future__ import annotations

import logging
from typing import Any, Protocol

from eol_kb.graph.state import KnowledgeState

logger = logging.getLogger(__name__)


class HybridRetriever(Protocol):
    """混合检索器协议（与 Java HybridRetriever.java 同构）"""

    async def retrieve(self, query: str, top_k: int, kb_id: str | None = None) -> list[dict[str, Any]]: ...


class RetrieverNode:
    """RAG 三阶段召回节点（BM25 + 向量 + Reranker）"""

    def __init__(self, hybrid_retriever: HybridRetriever, top_k: int = 20):
        self.hybrid_retriever = hybrid_retriever
        self.top_k = top_k

    async def __call__(self, state: KnowledgeState) -> dict[str, Any]:
        query = state.get("rewritten_query") or state.get("query", "")
        # ★ v4: 从 state 读 kb_id，过滤召回范围
        kb_id = state.get("kb_id") or None
        try:
            docs = await self.hybrid_retriever.retrieve(query, self.top_k, kb_id=kb_id)
            logger.debug(
                "[RetrieverNode] query='%s' kb_id=%s 召回 %d 篇",
                query,
                kb_id,
                len(docs),
            )
            return {"retrieved_docs": docs}
        except Exception as e:
            logger.error("[RetrieverNode] 召回失败: %s", e)
            return {"retrieved_docs": []}