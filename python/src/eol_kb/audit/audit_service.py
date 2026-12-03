"""审计服务（Python 端，与 Java 端 AuditService.java 同构）。

写入 MySQL（SQLAlchemy）+ ES（HTTP）。
"""
from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx

logger = logging.getLogger(__name__)


@dataclass
class AuditLog:
    """审计日志数据结构。"""

    id: int | None = None
    user_id: int = 0
    user_name: str | None = None
    source: str = "web"
    query: str = ""
    intent: str | None = None
    relevance_score: float | None = None
    cited_doc_ids: str | None = None
    answer: str = ""
    human_review: bool = False
    human_review_result: str | None = None
    human_review_approver: str | None = None
    rewrite_count: int = 0
    duration_ms: int = 0
    error_msg: str | None = None
    permission_doc_count: int | None = None
    create_time: datetime | None = None


class AuditService:
    """异步审计落库服务（MySQL + ES 双写）。"""

    def __init__(
        self,
        es_url: str = "http://127.0.0.1:9200",
        es_index: str = "kb_audit_log",
        es_enabled: bool = True,
        mysql_enabled: bool = False,
        mysql_dsn: str = "",
    ):
        self.es_url = es_url.rstrip("/")
        self.es_index = es_index
        self.es_enabled = es_enabled
        self.mysql_enabled = mysql_enabled
        self.mysql_dsn = mysql_dsn
        self._client = httpx.AsyncClient(timeout=10.0)
        self._mysql_pool = None

    async def start(self) -> None:
        """启动 MySQL 连接池（可选）。"""
        if self.mysql_enabled and self.mysql_dsn:
            try:
                import aiomysql

                self._mysql_pool = await aiomysql.create_pool(
                    self.mysql_dsn,
                    minsize=2,
                    maxsize=8,
                    autocommit=True,
                )
                logger.info("[AuditService] MySQL 连接池已启动")
            except Exception as e:
                logger.warning("[AuditService] MySQL 启动失败: %s", e)
                self.mysql_enabled = False

    async def record_async(self, log: AuditLog) -> None:
        """异步落库（MySQL + ES 双写）。"""
        log.create_time = log.create_time or datetime.now()
        try:
            await asyncio.gather(
                self._write_mysql(log),
                self._write_es(log),
                return_exceptions=True,
            )
            logger.info(
                "[AuditService] 审计落库完成 user_id=%s intent=%s",
                log.user_id,
                log.intent,
            )
        except Exception as e:
            logger.exception("[AuditService] 审计落库失败: %s", e)

    async def _write_mysql(self, log: AuditLog) -> None:
        if not self.mysql_enabled or not self._mysql_pool:
            return
        try:
            sql = """
                INSERT INTO kb_audit_log (
                    user_id, user_name, source, query, intent, relevance_score,
                    cited_doc_ids, answer, human_review, human_review_result,
                    human_review_approver, rewrite_count, duration_ms,
                    error_msg, permission_doc_count, create_time
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,
                    %s, %s, %s, %s, %s, %s
                )
            """
            async with self._mysql_pool.acquire() as conn:
                async with conn.cursor() as cur:
                    await cur.execute(
                        sql,
                        (
                            log.user_id,
                            log.user_name,
                            log.source,
                            log.query,
                            log.intent,
                            log.relevance_score,
                            log.cited_doc_ids,
                            log.answer,
                            log.human_review,
                            log.human_review_result,
                            log.human_review_approver,
                            log.rewrite_count,
                            log.duration_ms,
                            log.error_msg,
                            log.permission_doc_count,
                            log.create_time,
                        ),
                    )
                    log.id = cur.lastrowid
        except Exception as e:
            logger.error("[AuditService] MySQL 写入失败: %s", e)

    async def _write_es(self, log: AuditLog) -> None:
        if not self.es_enabled:
            return
        try:
            doc = {
                "id": log.id,
                "userId": log.user_id,
                "userName": log.user_name,
                "source": log.source,
                "query": log.query,
                "intent": log.intent,
                "relevanceScore": log.relevance_score,
                "citedDocIds": log.cited_doc_ids,
                "answer": log.answer,
                "humanReview": log.human_review,
                "humanReviewResult": log.human_review_result,
                "humanReviewApprover": log.human_review_approver,
                "rewriteCount": log.rewrite_count,
                "durationMs": log.duration_ms,
                "errorMsg": log.error_msg,
                "permissionDocCount": log.permission_doc_count,
                "createTime": log.create_time.isoformat() if log.create_time else None,
            }
            url = f"{self.es_url}/{self.es_index}/_doc"
            resp = await self._client.post(url, json=doc)
            resp.raise_for_status()
        except Exception as e:
            logger.warning("[AuditService] ES 写入失败（不影响主流程）: %s", e)

    @staticmethod
    def build_from_state(
        state: dict[str, Any],
        duration_ms: int,
        source: str = "kb_agent",
    ) -> AuditLog:
        """从 state dict 构造 AuditLog。"""
        return AuditLog(
            user_id=int(state.get("userId") or 0),
            user_name=state.get("userName"),
            source=source,
            query=state.get("query", ""),
            intent=state.get("intent"),
            relevance_score=state.get("avgRelevanceScore"),
            cited_doc_ids=json.dumps(state.get("citedDocIds", []), ensure_ascii=False),
            answer=state.get("answer", ""),
            human_review=bool(state.get("needsHumanReview")),
            human_review_result=state.get("humanReviewResult"),
            human_review_approver=state.get("humanReviewApprover"),
            rewrite_count=int(state.get("rewriteCount") or 0),
            duration_ms=duration_ms,
            error_msg=state.get("errorMsg"),
            permission_doc_count=state.get("permissionDocCount"),
        )

    async def close(self) -> None:
        await self._client.aclose()
        if self._mysql_pool:
            self._mysql_pool.close()
            await self._mysql_pool.wait_closed()
