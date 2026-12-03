"""Elasticsearch 检索器（Python 端，与 Java 端 EsBm25Retriever.java 同构）。

★ v5 改造：合并向量字段
- 文本字段：title（keyword + ik_max_word）、content（ik_max_word）
- 向量字段：embedding（dense_vector[1024], COSINE, HNSW）
- 索引：kb_document_chunk
- 查询：BM25 multi_match（title^3 + content）+ knn（embedding）
"""
from __future__ import annotations

import logging
from typing import Any

from elasticsearch import Elasticsearch, ApiError

logger = logging.getLogger(__name__)


# 索引 mapping（含 dense_vector 字段）—— 懒加载创建
def build_index_mapping(dim: int = 1024, m: int = 16, ef_construction: int = 200) -> dict[str, Any]:
    """构造 ES 索引 mapping（BM25 + dense_vector 混合）。"""
    return {
        "settings": {
            "index": {
                "knn": True,  # ★ 启用 knn 搜索
                "number_of_shards": 1,
                "number_of_replicas": 0,
            }
        },
        "mappings": {
            "properties": {
                "chunkId": {"type": "long"},
                "docId": {"type": "long"},
                "title": {
                    "type": "text",
                    "analyzer": "ik_max_word",
                    "fields": {"keyword": {"type": "keyword"}},
                },
                "content": {"type": "text", "analyzer": "ik_max_word"},
                "kbId": {"type": "keyword"},
                "source": {"type": "keyword"},
                "url": {"type": "keyword"},
                "visibleDeptIds": {"type": "long"},
                "securityLevel": {"type": "keyword"},
                "requiredPerms": {"type": "keyword"},
                "visibleUserIds": {"type": "long"},
                "updatedAt": {"type": "date"},
                # ★ v5: dense_vector 字段（HNSW 索引）
                "embedding": {
                    "type": "dense_vector",
                    "dims": dim,
                    "index": True,
                    "similarity": "cosine",
                    "index_options": {
                        "type": "hnsw",
                        "m": m,
                        "ef_construction": ef_construction,
                    },
                },
            }
        },
    }


class EsBm25Retriever:
    """ES 检索器（BM25 文本 + dense_vector 向量，单索引承载双路召回）。"""

    def __init__(
        self,
        es_host: str = "http://127.0.0.1:9200",
        es_username: str | None = None,
        es_password: str | None = None,
        index_name: str = "kb_document_chunk",
        embedding_dim: int = 1024,
        hnsw_m: int = 16,
        hnsw_ef_construction: int = 200,
    ):
        auth = (es_username, es_password) if es_username and es_password else None
        self.es = Elasticsearch(es_host, basic_auth=auth, request_timeout=10)
        self.index_name = index_name
        self.embedding_dim = embedding_dim
        self.hnsw_m = hnsw_m
        self.hnsw_ef_construction = hnsw_ef_construction
        self._mapping_ensured = False

    def _ensure_mapping(self) -> None:
        """★ v5: 懒加载创建索引（首次 search/index_document 前调用）。"""
        if self._mapping_ensured:
            return
        try:
            if not self.es.indices.exists(index=self.index_name):
                mapping = build_index_mapping(
                    dim=self.embedding_dim,
                    m=self.hnsw_m,
                    ef_construction=self.hnsw_ef_construction,
                )
                self.es.indices.create(index=self.index_name, body=mapping)
                logger.info(
                    "[EsBm25Retriever] 创建索引 %s（含 dense_vector[%d] HNSW M=%d efConstruction=%d）",
                    self.index_name,
                    self.embedding_dim,
                    self.hnsw_m,
                    self.hnsw_ef_construction,
                )
            self._mapping_ensured = True
        except Exception as e:
            logger.warning("[EsBm25Retriever] _ensure_mapping 失败（将继续尝试操作）: %s", e)

    def search(self, query: str, top_k: int, kb_id: str | None = None) -> list[dict[str, Any]]:
        """BM25 召回 Top-K。

        ★ v4: 新增 kb_id 过滤参数，None/空表示不过滤。
        """
        self._ensure_mapping()
        try:
            must_clauses: list[dict[str, Any]] = [
                {
                    "multi_match": {
                        "query": query,
                        "fields": ["title^3", "content"],
                        "type": "best_fields",
                    }
                }
            ]
            if kb_id:
                must_clauses.append({"term": {"kbId": kb_id}})

            resp = self.es.search(
                index=self.index_name,
                size=top_k,
                query={"bool": {"must": must_clauses}},
            )
            results: list[dict[str, Any]] = []
            for hit in resp["hits"]["hits"]:
                src = hit.get("_source") or {}
                results.append(
                    {
                        "docId": src.get("docId"),
                        "title": src.get("title"),
                        "content": src.get("content"),
                        "score": hit.get("_score", 0.0),
                        "permission": {
                            "visibleDeptIds": src.get("visibleDeptIds", []),
                            "securityLevel": src.get("securityLevel", "internal"),
                            "requiredPerms": src.get("requiredPerms", []),
                        },
                        "kb_id": src.get("kbId", "default"),
                        "bm25Rank": len(results) + 1,
                    }
                )
            logger.debug("[EsBm25Retriever] query='%s' kb_id=%s 命中 %d 篇", query, kb_id, len(results))
            return results
        except ApiError as e:
            logger.error("[EsBm25Retriever] ES 搜索失败: %s", e)
            return []
        except Exception as e:
            logger.exception("[EsBm25Retriever] ES 搜索异常: %s", e)
            return []

    def index_document(self, doc: dict[str, Any]) -> None:
        """同步索引文档（供 DocumentSyncService 调用）。"""
        self._ensure_mapping()
        try:
            # ★ v4: 确保 kbId 字段存在（兼容旧文档）
            if "kbId" not in doc:
                doc["kbId"] = "default"
            self.es.index(
                index=self.index_name,
                id=str(doc.get("docId")),
                document=doc,
            )
        except Exception as e:
            logger.error("[EsBm25Retriever] 索引文档失败 docId=%s: %s", doc.get("docId"), e)

    def delete_by_doc_id(self, doc_id: int | str) -> int:
        """★ v4: 删除某 doc_id 的所有 chunk（按 _id 模式不便，改用 delete_by_query docId）。"""
        try:
            resp = self.es.delete_by_query(
                index=self.index_name,
                query={"term": {"docId": int(doc_id)}},
                refresh=True,
            )
            deleted_count = resp.get("deleted", 0)
            logger.info("[EsBm25Retriever] doc_id=%s 删除 %d 条", doc_id, deleted_count)
            return deleted_count
        except Exception as e:
            logger.error("[EsBm25Retriever] 删除 doc_id=%s 失败: %s", doc_id, e)
            return 0

    def delete_by_kb_id(self, kb_id: str) -> int:
        """★ v4: 删除某 kb_id 的所有文档。"""
        try:
            resp = self.es.delete_by_query(
                index=self.index_name,
                query={"term": {"kbId": kb_id}},
                refresh=True,
            )
            deleted_count = resp.get("deleted", 0)
            logger.info("[EsBm25Retriever] kb_id=%s 删除 %d 条", kb_id, deleted_count)
            return deleted_count
        except Exception as e:
            logger.error("[EsBm25Retriever] 删除 kb_id=%s 失败: %s", kb_id, e)
            return 0
