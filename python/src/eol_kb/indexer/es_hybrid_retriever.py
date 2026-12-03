"""ES 混合检索器（v5 替代 MilvusHybridRetriever）。

★ 流水线：
1. BM25 关键词召回（ES Top-K×2）
2. 向量召回（ES dense_vector knn Top-K×2）
3. RRF 融合去重
4. BGE-reranker 重排（Top-K 精排）

★ 与 MilvusHybridRetriever 对比：
- 旧：BM25 (ES) + 向量 (Milvus) → 客户端 RRF → BGE rerank
- 新：BM25 (ES) + 向量 (ES dense_vector) → 客户端 RRF → BGE rerank
- 融合算法（_rrf_fusion）保持完全一致，零回归
"""
from __future__ import annotations

import logging
import time
from typing import Any

from .bge_reranker import BgeReranker
from .bm25_retriever import EsBm25Retriever
from .es_vector_store import EsVectorStore

logger = logging.getLogger(__name__)


class EsHybridRetriever:
    """生产级三阶段混合检索器（v5：ES 一站式）。"""

    RRF_K = 60
    BM25_WEIGHT = 0.4
    VECTOR_WEIGHT = 0.6

    def __init__(
        self,
        bm25_retriever: EsBm25Retriever,
        vector_store: EsVectorStore,
        bge_reranker: BgeReranker,
        embedding_service,  # 避免循环引用，按需注入
        bm25_weight: float = 0.4,
        vector_weight: float = 0.6,
    ):
        self.bm25_retriever = bm25_retriever
        self.vector_store = vector_store
        self.bge_reranker = bge_reranker
        self.embedding_service = embedding_service
        self.bm25_weight = bm25_weight
        self.vector_weight = vector_weight

    async def retrieve(
        self,
        query: str,
        top_k: int,
        kb_id: str | None = None,
    ) -> list[dict[str, Any]]:
        """三阶段召回 Top-K 文档。

        Args:
            query: 用户查询
            top_k: 最终返回数量
            kb_id: 可选 KB 过滤

        Returns:
            list[dict]: 重排后 top_k 文档
        """
        start = time.time()

        # Stage 1: BM25 关键词召回（带 kb_id 过滤）
        bm25_hits = self.bm25_retriever.search(query, top_k * 2, kb_id=kb_id)
        logger.debug("[EsHybridRetriever] BM25 召回 %d 篇 kb_id=%s", len(bm25_hits), kb_id)

        # Stage 2: 向量召回（带 kb_id 过滤）
        query_emb = await self.embedding_service.embed(query)
        vector_hits = self.vector_store.search(query_emb, top_k * 2, kb_id=kb_id)
        logger.debug("[EsHybridRetriever] 向量召回 %d 篇 kb_id=%s", len(vector_hits), kb_id)

        # Stage 3: RRF 融合
        fused = self._rrf_fusion(bm25_hits, vector_hits)
        logger.debug("[EsHybridRetriever] RRF 融合后 %d 篇", len(fused))

        # Stage 4: BGE-reranker 重排
        reranked = self.bge_reranker.rerank(query, fused, top_k)
        logger.debug(
            "[EsHybridRetriever] 重排后 %d 篇，耗时 %d ms",
            len(reranked),
            int((time.time() - start) * 1000),
        )
        return reranked

    def _rrf_fusion(
        self,
        bm25_hits: list[dict[str, Any]],
        vector_hits: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """RRF (Reciprocal Rank Fusion) 融合去重。

        公式：score = Σ weight / (k + rank_i)，k 通常取 60。
        与 MilvusHybridRetriever._rrf_fusion 完全一致。
        """
        fused_map: dict[int, dict[str, Any]] = {}
        fused_scores: dict[int, float] = {}

        # BM25 排名贡献
        for i, doc in enumerate(bm25_hits):
            doc_id = int(doc["docId"])
            if doc_id not in fused_map:
                fused_map[doc_id] = doc
            fused_scores[doc_id] = fused_scores.get(doc_id, 0.0) + self.bm25_weight / (
                self.RRF_K + (i + 1)
            )

        # 向量排名贡献（补全 content）
        for i, doc in enumerate(vector_hits):
            doc_id = int(doc["docId"])
            if doc_id not in fused_map or fused_map[doc_id].get("content") is None:
                fused_map[doc_id] = doc
            fused_scores[doc_id] = fused_scores.get(doc_id, 0.0) + self.vector_weight / (
                self.RRF_K + (i + 1)
            )

        # 排序
        sorted_items = sorted(fused_scores.items(), key=lambda x: x[1], reverse=True)
        result: list[dict[str, Any]] = []
        for doc_id, score in sorted_items:
            doc = dict(fused_map[doc_id])
            doc["rrfScore"] = score
            result.append(doc)
        return result
