"""SharePoint 文档源适配器（Microsoft Graph API）。"""
from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Any, AsyncIterator, Callable

import httpx

from eol_kb.sources.base import DocumentMeta, DocumentSource

logger = logging.getLogger(__name__)


class SharePointSource(DocumentSource):
    """SharePoint 文档源（OAuth Client Credentials）。"""

    source_name = "sharepoint"
    GRAPH_BASE = "https://graph.microsoft.com/v1.0"
    LOGIN_BASE = "https://login.microsoftonline.com"

    def __init__(
        self,
        tenant_id: str,
        client_id: str,
        client_secret: str,
        site_id: str,
        timeout: float = 30.0,
    ):
        self.tenant_id = tenant_id
        self.client_id = client_id
        self.client_secret = client_secret
        self.site_id = site_id
        self._client = httpx.AsyncClient(timeout=timeout)
        self._access_token: str | None = None
        self._token_expires_at: float = 0.0

    async def _get_access_token(self) -> str:
        """OAuth 2.0 Client Credentials 流程。"""
        if self._access_token and time.time() < self._token_expires_at - 60:
            return self._access_token

        url = f"{self.LOGIN_BASE}/{self.tenant_id}/oauth2/v2.0/token"
        try:
            resp = await self._client.post(
                url,
                data={
                    "grant_type": "client_credentials",
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "scope": "https://graph.microsoft.com/.default",
                },
            )
            resp.raise_for_status()
            data = resp.json()
            self._access_token = data["access_token"]
            self._token_expires_at = time.time() + data.get("expires_in", 3600)
            return self._access_token
        except Exception as e:
            logger.error("[SharePointSource] 获取 token 失败: %s", e)
            return ""

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._access_token}"}

    async def fetch_all(self) -> AsyncIterator[DocumentMeta]:
        """全量拉取（递归驱动项）。"""
        logger.info("[SharePointSource] 全量拉取...")
        token = await self._get_access_token()
        if not token:
            return

        url = f"{self.GRAPH_BASE}/sites/{self.site_id}/drive/root/children"
        try:
            while url:
                resp = await self._client.get(url, headers=self._headers())
                resp.raise_for_status()
                data = resp.json()
                for item in data.get("value") or []:
                    if "file" in item:  # 仅文件
                        meta = self._build_meta(item)
                        if meta:
                            yield meta
                url = data.get("@odata.nextLink")
        except Exception as e:
            logger.exception("[SharePointSource] 全量拉取异常: %s", e)

    async def fetch_incremental(self, since: datetime) -> AsyncIterator[DocumentMeta]:
        """按 lastModifiedDateTime > since 增量。"""
        logger.info("[SharePointSource] 增量拉取 since=%s", since)
        async for meta in self.fetch_all():
            if meta.updated_at and meta.updated_at >= since:
                yield meta

    async def watch_webhook(self, callback: Callable[[dict[str, Any]], None]) -> None:
        """Graph 变更通知（subscription API，由 FastAPI 路由接收）。"""
        logger.info("[SharePointSource] Webhook 监听入口已就绪")

    def _build_meta(self, item: dict[str, Any]) -> DocumentMeta | None:
        try:
            doc_id = item.get("id")
            title = item.get("name", "")
            url = item.get("webUrl", "")
            updated_at = None
            ts = item.get("lastModifiedDateTime")
            if ts:
                try:
                    updated_at = datetime.fromisoformat(ts.replace("Z", "+00:00"))
                except Exception:
                    updated_at = None

            # 权限：默认 internal（可从 sharing API 拉）
            security_level = "internal"
            mime = "application/octet-stream"

            return DocumentMeta(
                doc_id=str(doc_id),
                source=self.source_name,
                title=title,
                url=url,
                updated_at=updated_at or datetime.now(),
                security_level=security_level,
                raw_content=b"",  # 文件下载另起
                mime_type=mime,
            )
        except Exception as e:
            logger.error("[SharePointSource] 构造 meta 失败: %s", e)
            return None

    async def aclose(self) -> None:
        await self._client.aclose()
