"""ES dense_vector 向量存储（替代 Milvus，v5 迁移）。

★ 设计：
- 与 EsBm25Retriever 共用同一索引（kb_document_chunk），共享 dense_vector 字段
- 接口与旧的 MilvusVectorStore 对齐，main.py 替换 import 即可
- 单次 ES 写入同时完成 BM25 索引 + 向量索引（dense_vector 字段）
- knn 召回时通过 kbId 过滤实现多 KB 隔离

★ 与 MilvusVectorStore 对比：
- Milvus：HNSW 独立服务，collection 隔离
- ES：同索引，dense_vector 字段 + knn 查询
"""
from __future__ import annotations

import logging
from typing import Any

from elasticsearch import Elasticsearch

from .bm25_retriever import build_index_mapping

logger = logging.getLogger(__name__)


class EsVectorStore:
    """ES dense_vector 字段封装（替代 MilvusVectorStore）。"""

    DEFAULT_DIM = 1024
    DEFAULT_INDEX = "kb_document_chunk"

    def __init__(
        self,
        es: Elasticsearch,
        index_name: str = DEFAULT_INDEX,
        dim: int = DEFAULT_DIM,
        hnsw_m: int = 16,
        hnsw_ef_construction: int = 200,
    ):
        self.es = es
        self.index_name = index_name
        self.dim = dim
        self.hnsw_m = hnsw_m
        self.hnsw_ef_construction = hnsw_ef_construction
        self._ensure_mapping()

    def _ensure_mapping(self) -> None:
        """确保索引存在（包含 dense_vector 字段）。与 EsBm25Retriever 共享。"""
        try:
            if not self.es.indices.exists(index=self.index_name):
                mapping = build_index_mapping(
                    dim=self.dim,
                    m=self.hnsw_m,
                    ef_construction=self.hnsw_ef_construction,
                )
                self.es.indices.create(index=self.index_name, body=mapping)
                logger.info(
                    "[EsVectorStore] 创建索引 %s（含 dense_vector[%d] HNSW）",
                    self.index_name,
                    self.dim,
                )
        except Exception as e:
            logger.warning("[EsVectorStore] _ensure_mapping 异常: %s", e)

    def insert(
        self,
        chunk_id: int,
        content: str,
        embedding: list[float],
        visible_dept_ids: list[int] | None = None,
        security_level: str = "internal",
        doc_id: int = 0,
        source: str = "",
        kb_id: str = "default",
        title: str = "",
        url: str = "",
        required_perms: list[str] | None = None,
        visible_user_ids: list[int] | None = None,
    ) -> None:
        """单条 chunk 写入 ES（含 BM25 文本 + dense_vector 向量）。

        ★ 与 MilvusVectorStore.insert() 字段对齐
        """
        self._ensure_mapping()
        try:
            # 截断 content 避免超 8KB
            content_truncated = (content or "")[:8192]
            body = {
                "chunkId": chunk_id,
                "docId": doc_id,
                "content": content_truncated,
                "embedding": list(embedding) if embedding else [],
                "visibleDeptIds": visible_dept_ids or [],
                "securityLevel": security_level,
                "requiredPerms": required_perms or [],
                "visibleUserIds": visible_user_ids or [],
                "source": source or "",
                "title": title or "",
                "url": url or "",
                "kbId": kb_id or "default",
            }
            # ★ v5: 与 Milvus 不同，ES 用 chunk_id 作 _id 便于去重
            self.es.index(
                index=self.index_name,
                id=str(chunk_id),
                document=body,
                refresh=False,  # 批量写入时延优
            )
        except Exception as e:
            logger.error("[EsVectorStore] 插入失败 chunk_id=%s: %s", chunk_id, e)

    def search(
        self,
        query_embedding: list[float],
        top_k: int = 20,
        kb_id: str | None = None,
        num_candidates: int = 100,
    ) -> list[dict[str, Any]]:
        """向量 knn 召回 Top-K。

        Args:
            query_embedding: 1024 维向量
            top_k: 返回数量
            kb_id: 可选过滤
            num_candidates: knn 候选数（> top_k，越大越准但越慢）

        Returns:
            list[dict]: 命中列表，字段与 MilvusVectorStore.search() 对齐
        """
        if not query_embedding:
            return []
        try:
            # ★ ES 8.x knn 查询语法
            knn_block: dict[str, Any] = {
                "field": "embedding",
                "query_vector": list(query_embedding),
                "k": top_k,
                "num_candidates": max(num_candidates, top_k),
            }
            if kb_id:
                knn_block["filter"] = {"term": {"kbId": kb_id}}

            resp = self.es.search(
                index=self.index_name,
                knn=knn_block,
                size=top_k,
                _source=[
                    "docId",
                    "chunkId",
                    "content",
                    "visibleDeptIds",
                    "securityLevel",
                    "requiredPerms",
                    "source",
                    "title",
                    "kbId",
                ],
            )
            hits: list[dict[str, Any]] = []
            for i, hit in enumerate(resp["hits"]["hits"]):
                src = hit.get("_source") or {}
                hits.append(
                    {
                        "docId": src.get("docId"),
                        "chunkId": src.get("chunkId"),
                        "content": src.get("content"),
                        "score": float(hit.get("_score", 0.0)),
                        "permission": {
                            "visibleDeptIds": src.get("visibleDeptIds") or [],
                            "securityLevel": src.get("securityLevel", "internal"),
                            "requiredPerms": src.get("requiredPerms") or [],
                        },
                        "source": src.get("source", ""),
                        "title": src.get("title", ""),
                        "kb_id": src.get("kbId", "default"),
                        "vectorRank": i + 1,
                    }
                )
            logger.debug(
                "[EsVectorStore] knn 召回 %d 篇 kb_id=%s",
                len(hits),
                kb_id,
            )
            return hits
        except Exception as e:
            logger.error("[EsVectorStore] knn 搜索失败: %s", e)
            return []

    def delete_by_doc_id(self, doc_id: int) -> int:
        """删除某文档的所有 chunk。"""
        try:
            resp = self.es.delete_by_query(
                index=self.index_name,
                query={"term": {"docId": int(doc_id)}},
                refresh=True,
            )
            deleted = resp.get("deleted", 0)
            logger.info("[EsVectorStore] doc_id=%s 删除 %d 条", doc_id, deleted)
            return deleted
        except Exception as e:
            logger.error("[EsVectorStore] 删除 doc_id=%s 失败: %s", doc_id, e)
            return 0

    def delete_by_kb_id(self, kb_id: str) -> int:
        """删除某 KB 的所有 chunk。"""
        try:
            resp = self.es.delete_by_query(
                index=self.index_name,
                query={"term": {"kbId": kb_id}},
                refresh=True,
            )
            deleted = resp.get("deleted", 0)
            logger.info("[EsVectorStore] kb_id=%s 删除 %d 条", kb_id, deleted)
            return deleted
        except Exception as e:
            logger.error("[EsVectorStore] 删除 kb_id=%s 失败: %s", kb_id, e)
            return 0
