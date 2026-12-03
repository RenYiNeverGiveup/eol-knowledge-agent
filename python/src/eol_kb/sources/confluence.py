"""Confluence 文档源适配器（生产级，与 Java 端 ConfluenceSource.java 同构）。

API 文档：https://developer.atlassian.com/cloud/confluence/rest/v1/intro/
认证：Basic Auth（邮箱 + API Token）
"""
from __future__ import annotations

import base64
import logging
from datetime import datetime
from typing import Any, AsyncIterator, Callable

import httpx

from eol_kb.sources.base import DocumentMeta, DocumentSource

logger = logging.getLogger(__name__)


class ConfluenceSource(DocumentSource):
    """Confluence 文档源适配器（v1 REST API）。"""

    source_name = "confluence"

    def __init__(
        self,
        base_url: str,
        email: str,
        api_token: str,
        timeout: float = 30.0,
        page_size: int = 25,
    ):
        self.base_url = base_url.rstrip("/")
        self.email = email
        self.api_token = api_token
        self.page_size = page_size
        auth_str = base64.b64encode(f"{email}:{api_token}".encode()).decode()
        self._client = httpx.AsyncClient(
            timeout=timeout,
            headers={
                "Authorization": f"Basic {auth_str}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
        )

    async def fetch_all(self) -> AsyncIterator[DocumentMeta]:
        """全量分页拉取所有页面。"""
        logger.info("[ConfluenceSource] 全量拉取...")
        start = 0
        total = 0
        try:
            while True:
                url = f"{self.base_url}/wiki/rest/api/content/search"
                params = {
                    "cql": "type=page",
                    "limit": self.page_size,
                    "start": start,
                    "expand": "version,space,metadata.labels",
                }
                resp = await self._client.get(url, params=params)
                resp.raise_for_status()
                data = resp.json()

                results = data.get("results") or []
                if not results:
                    break

                for page in results:
                    meta = await self._build_meta(page)
                    if meta:
                        yield meta
                        total += 1

                links = data.get("_links") or {}
                if not links.get("next"):
                    break
                start += self.page_size
            logger.info("[ConfluenceSource] 全量拉取完成 共 %d 篇", total)
        except Exception as e:
            logger.exception("[ConfluenceSource] 全量拉取异常: %s", e)

    async def fetch_incremental(self, since: datetime) -> AsyncIterator[DocumentMeta]:
        """按 lastModified > since 增量拉取。"""
        logger.info("[ConfluenceSource] 增量拉取 since=%s", since)
        async for meta in self.fetch_all():
            if meta.updated_at and meta.updated_at >= since:
                yield meta

    async def watch_webhook(self, callback: Callable[[dict[str, Any]], None]) -> None:
        """Confluence Webhook：page_created / page_updated（由 FastAPI 路由接收）。"""
        logger.info("[ConfluenceSource] Webhook 监听入口已就绪")

    async def _build_meta(self, page: dict[str, Any]) -> DocumentMeta | None:
        try:
            doc_id = page.get("id")
            title = page.get("title", "")
            webui = (page.get("_links") or {}).get("webui", "")
            url = f"{self.base_url}/wiki{webui}"

            version = page.get("version") or {}
            updated_at = None
            when = version.get("when")
            if when:
                try:
                    updated_at = datetime.fromisoformat(when.replace("Z", "+00:00"))
                except Exception:
                    updated_at = None

            # 权限：默认 internal，按 space.key 推断
            space = page.get("space") or {}
            security_level = "internal"

            # 下载内容
            content = await self._download_content(doc_id)

            return DocumentMeta(
                doc_id=str(doc_id),
                source=self.source_name,
                title=title,
                url=url,
                updated_at=updated_at or datetime.now(),
                security_level=security_level,
                raw_content=content,
                mime_type="text/html",
            )
        except Exception as e:
            logger.error("[ConfluenceSource] 构造 meta 失败: %s", e)
            return None

    async def _download_content(self, page_id: str) -> bytes:
        """下载页面 HTML 内容。"""
        try:
            url = f"{self.base_url}/wiki/rest/api/content/{page_id}"
            params = {"expand": "body.storage"}
            resp = await self._client.get(url, params=params)
            resp.raise_for_status()
            data = resp.json()
            html = (data.get("body") or {}).get("storage", {}).get("value", "")
            return html.encode("utf-8")
        except Exception as e:
            logger.warning("[ConfluenceSource] 下载失败 page_id=%s: %s", page_id, e)
            return b""

    async def aclose(self) -> None:
        await self._client.aclose()
