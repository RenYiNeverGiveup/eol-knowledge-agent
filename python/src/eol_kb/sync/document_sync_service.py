"""文档同步服务（Python 端，与 Java 端 DocumentSyncService.java 同构）。

★ v5 改造：合并 Milvus + ES 双写为单 ES 写入（dense_vector + 文本同索引）

职责：
- 每天 02:00 全量同步所有源
- Webhook 增量同步（飞书/钉钉/Confluence/SharePoint）
- 流程：拉取 → 解析 → 切片 → Embedding → ES（BM25 文本 + dense_vector 一次写入）
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any

from apscheduler.schedulers.asyncio import AsyncIOScheduler

from eol_kb.embedding.embedding_service import EmbeddingService
from eol_kb.indexer.es_vector_store import EsVectorStore
from eol_kb.parser.document_parser import DocumentParser
from eol_kb.sources.base import DocumentMeta, DocumentSource
from eol_kb.splitter.text_splitter import StructureAwareTextSplitter

logger = logging.getLogger(__name__)


class DocumentSyncService:
    """生产级文档同步服务（v5：单 ES 写入）。"""

    def __init__(
        self,
        sources: list[DocumentSource],
        parsers: list[DocumentParser],
        splitter: StructureAwareTextSplitter,
        embedding_service: EmbeddingService,
        vector_store: EsVectorStore,
    ):
        self.sources = sources
        self.parsers = parsers
        self.splitter = splitter
        self.embedding_service = embedding_service
        self.vector_store = vector_store
        self._scheduler: AsyncIOScheduler | None = None

    def start_scheduler(self, cron_hour: int = 2, cron_minute: int = 0) -> None:
        """启动定时任务（每天 02:00 全量同步）。"""
        self._scheduler = AsyncIOScheduler()
        self._scheduler.add_job(
            self.full_sync_all,
            "cron",
            hour=cron_hour,
            minute=cron_minute,
            id="full_sync",
        )
        self._scheduler.start()
        logger.info("[DocumentSyncService] 定时任务已启动：每天 %02d:%02d 全量同步", cron_hour, cron_minute)

    def stop_scheduler(self) -> None:
        if self._scheduler:
            self._scheduler.shutdown()
            logger.info("[DocumentSyncService] 定时任务已停止")

    async def full_sync_all(self) -> None:
        """全量同步所有源。"""
        logger.info("[DocumentSyncService] ===== 开始全量同步 =====")
        for source in self.sources:
            try:
                count = 0
                async for meta in source.fetch_all():
                    await self.ingest_document(meta)
                    count += 1
                logger.info("[DocumentSyncService] %s 同步完成 %d 篇", source.source_name, count)
            except Exception as e:
                logger.exception("[DocumentSyncService] %s 全量同步失败: %s", source.source_name, e)
        logger.info("[DocumentSyncService] ===== 全量同步完成 =====")

    async def incremental_sync(self, source_name: str, since: datetime) -> None:
        """单源增量同步。"""
        logger.info("[DocumentSyncService] 增量同步 source=%s since=%s", source_name, since)
        for source in self.sources:
            if source.source_name != source_name:
                continue
            try:
                async for meta in source.fetch_incremental(since):
                    await self.ingest_document(meta)
            except Exception as e:
                logger.exception("[DocumentSyncService] %s 增量失败: %s", source_name, e)

    async def ingest_document(self, meta: DocumentMeta) -> None:
        """处理单个文档：解析 → 切片 → Embedding → ES（BM25 + dense_vector 单次写入）。"""
        import time

        start = time.time()
        try:
            text = self._parse_content(meta)
            if not text or not text.strip():
                logger.warning("[DocumentSyncService] 文档解析为空 doc_id=%s", meta.doc_id)
                return

            chunks = self.splitter.split(text)
            logger.debug("[DocumentSyncService] doc_id=%s 切分为 %d 块", meta.doc_id, len(chunks))

            # 每块 Embedding + 写入
            try:
                doc_id_int = int(meta.doc_id)
            except (ValueError, TypeError):
                doc_id_int = abs(hash(meta.doc_id)) % (10**12)

            embeddings = await self.embedding_service.embed_batch(chunks)
            for i, (chunk, emb) in enumerate(zip(chunks, embeddings)):
                chunk_id = doc_id_int * 1000 + i
                # ★ v5: 单次 ES 写入（BM25 文本 + dense_vector 向量同索引）
                self.vector_store.insert(
                    chunk_id=chunk_id,
                    content=chunk,
                    embedding=emb,
                    visible_dept_ids=meta.visible_dept_ids,
                    security_level=meta.security_level,
                    doc_id=doc_id_int,
                    source=meta.source,
                    kb_id=meta.kb_id,
                    title=meta.title,
                    url=meta.url,
                    required_perms=meta.required_perms,
                )

            logger.info(
                "[DocumentSyncService] 索引完成 doc_id=%s chunks=%d cost=%dms",
                meta.doc_id,
                len(chunks),
                int((time.time() - start) * 1000),
            )
        except Exception as e:
            logger.exception("[DocumentSyncService] 处理文档失败 doc_id=%s: %s", meta.doc_id, e)

    def _parse_content(self, meta: DocumentMeta) -> str:
        if not meta.raw_content:
            return ""
        for parser in self.parsers:
            if parser.supports(meta.mime_type):
                return parser.parse(meta.raw_content)
        logger.warning("[DocumentSyncService] 无可用 parser mime_type=%s", meta.mime_type)
        return ""
