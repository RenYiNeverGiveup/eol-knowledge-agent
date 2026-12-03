"""内置工具 · HTTP 请求（http_fetch）。

★ 安全：白名单域名 + 超时控制 + 大小限制。
★ 实现：复用 httpx.AsyncClient（与 OperatingCenterClient 一致）。
"""
from __future__ import annotations

import logging
from typing import Any

import httpx

from eol_kb.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)

# 白名单域名（生产环境可扩展到 Settings）
_ALLOWED_DOMAINS = (
    "api.github.com",
    "httpbin.org",
    "jsonplaceholder.typicode.com",
    "localhost",
    "127.0.0.1",
)


def register(registry: ToolRegistry) -> None:
    """注册 http_fetch 工具。"""
    _client: httpx.AsyncClient | None = None

    def _get_client() -> httpx.AsyncClient:
        nonlocal _client
        if _client is None or _client.is_closed:
            _client = httpx.AsyncClient(timeout=10.0, follow_redirects=True)
        return _client

    async def http_fetch(url: str, method: str = "GET") -> dict[str, Any]:
        """发起 HTTP 请求（仅白名单域名）。

        Args:
            url: 目标 URL（必须命中白名单域名）
            method: HTTP 方法（GET / POST）

        Returns:
            {"status": 200, "body": "..."} 或 {"error": "..."}
        """
        # 安全检查
        from urllib.parse import urlparse

        host = urlparse(url).netloc
        if not any(host.endswith(d) for d in _ALLOWED_DOMAINS):
            return {"url": url, "error": f"域名 {host} 不在白名单内"}

        method = method.upper()
        if method not in {"GET", "POST"}:
            return {"url": url, "error": f"不支持的方法: {method}"}

        try:
            client = _get_client()
            if method == "GET":
                resp = await client.get(url)
            else:
                resp = await client.post(url)

            body = resp.text[:4096]  # 截断
            return {
                "url": url,
                "status": resp.status_code,
                "body": body,
                "truncated": len(resp.text) > 4096,
            }
        except Exception as e:
            logger.exception("[http_fetch] 失败: %s", e)
            return {"url": url, "error": str(e)}

    registry.tool()(http_fetch)