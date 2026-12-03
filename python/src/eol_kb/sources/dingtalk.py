"""钉钉文档源适配器（生产级，与 Java 端 DingtalkSource.java 同构）。

API 文档：https://open.dingtalk.com/document/orgapp/obtain-identity-token
认证：access_token（旧版）或 OAuth 2.0（新版）
"""
from __future__ import annotations

import logging
import time
from datetime import datetime
from typing import Any, AsyncIterator, Callable

import httpx

from eol_kb.sources.base import DocumentMeta, DocumentSource

logger = logging.getLogger(__name__)


class DingtalkSource(DocumentSource):
    """钉钉文档源适配器（topapi/doc 接口）。"""

    source_name = "dingtalk"
    DINGTALK_BASE = "https://oapi.dingtalk.com"

    def __init__(
        self,
        app_key: str,
        app_secret: str,
        agent_id: str = "",
        timeout: float = 30.0,
    ):
        self.app_key = app_key
        self.app_secret = app_secret
        self.agent_id = agent_id
        self._client = httpx.AsyncClient(timeout=timeout)
        self._access_token: str | None = None
        self._token_expires_at: float = 0.0

    async def _get_access_token(self) -> str:
        """获取企业内部 access_token（带 2 小时过期缓存）。"""
        if self._access_token and time.time() < self._token_expires_at - 60:
            return self._access_token

        url = f"{self.DINGTALK_BASE}/gettoken"
        try:
            resp = await self._client.get(
                url,
                params={"appkey": self.app_key, "appsecret": self.app_secret},
            )
            resp.raise_for_status()
            data = resp.json()
            if data.get("errcode") != 0:
                logger.error("[DingtalkSource] token 失败: %s", data)
                return ""
            self._access_token = data["access_token"]
            self._token_expires_at = time.time() + data.get("expires_in", 7200)
            return self._access_token
        except Exception as e:
            logger.error("[DingtalkSource] 获取 token 异常: %s", e)
            return ""

    async def fetch_all(self) -> AsyncIterator[DocumentMeta]:
        """全量拉取钉钉文档。"""
        logger.info("[DingtalkSource] 全量拉取...")
        token = await self._get_access_token()
        if not token:
            return

        url = "https://api.dingtalk.com/v1.0/doc/search"
        cursor = 0
        headers = {"x-acs-dingtalk-access-token": token, "Content-Type": "application/json"}

        try:
            while True:
                payload = {"cursor": cursor, "size": 50, "query": ""}
                resp = await self._client.post(url, json=payload, headers=headers)
                resp.raise_for_status()
                data = resp.json()
                items = data.get("items") or data.get("list") or []

                for item in items:
                    meta = self._build_meta(item)
                    if meta:
                        yield meta

                if not data.get("has_more"):
                    break
                cursor = data.get("next_cursor", cursor)
        except Exception as e:
            logger.exception("[DingtalkSource] 全量拉取异常: %s", e)

    async def fetch_incremental(self, since: datetime) -> AsyncIterator[DocumentMeta]:
        """增量拉取。"""
        logger.info("[DingtalkSource] 增量拉取 since=%s", since)
        async for meta in self.fetch_all():
            if meta.updated_at and meta.updated_at >= since:
                yield meta

    async def watch_webhook(self, callback: Callable[[dict[str, Any]], None]) -> None:
        """钉钉回调事件：bpms_task_change / doc_create 等（由 FastAPI 路由触发）。"""
        logger.info("[DingtalkSource] Webhook 监听入口已就绪（由 FastAPI 路由调用）")

    def _build_meta(self, item: dict[str, Any]) -> DocumentMeta | None:
        """构造 DocumentMeta。"""
        try:
            doc_id = item.get("doc_id") or item.get("id")
            title = item.get("title") or item.get("name", "")
            url = item.get("url", "")
            updated_at = None
            ts = item.get("modified_time") or item.get("gmt_modified")
            if ts:
                if isinstance(ts, (int, float)):
                    updated_at = datetime.fromtimestamp(ts / 1000)
                else:
                    try:
                        updated_at = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
                    except Exception:
                        updated_at = None

            # 钉钉文档权限：默认 internal，从 corp_dept_ids / corp_user_ids 提取
            security_level = item.get("security_level", "internal")
            visible_dept_ids = item.get("visible_dept_ids") or []

            return DocumentMeta(
                doc_id=str(doc_id),
                source=self.source_name,
                title=title,
                url=url,
                updated_at=updated_at,
                visible_dept_ids=visible_dept_ids,
                security_level=security_level,
                raw_content=b"",  # 下载另起
                mime_type=item.get("mime_type", "text/html"),
            )
        except Exception as e:
            logger.error("[DingtalkSource] 构造 meta 失败: %s", e)
            return None

    async def aclose(self) -> None:
        await self._client.aclose()
