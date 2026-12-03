"""Operating-Center HTTP 客户端（Python 端）。

Python 端**不直接连 operating-center 数据库**，所有权限调用都过 Java Feign。

调用链路：
    Python LangGraph PermissionNode → HTTP → Java /internal/kb/permission/load
    → Java @FeignClient SysUserClient → operating-center-service /user/getUserInfo
"""
from __future__ import annotations

import logging
from typing import Any

import httpx

logger = logging.getLogger(__name__)


class OperatingCenterClient:
    """通过 HTTP 调 Java 端暴露的权限 API。"""

    def __init__(
        self,
        java_base_url: str = "http://kb-java-service",
        timeout: float = 10.0,
    ):
        self.java_base_url = java_base_url.rstrip("/")
        self._client = httpx.AsyncClient(timeout=timeout)

    async def load_user_permission(self, user_id: int) -> dict[str, Any]:
        """加载用户权限（对应 Java PermissionApiController /load）"""
        try:
            resp = await self._client.post(
                f"{self.java_base_url}/internal/kb/permission/load",
                json={"userId": user_id},
            )
            resp.raise_for_status()
            data = resp.json()
            if not data.get("isSuccess"):
                logger.warning("[OperatingCenterClient] load 失败: %s", data.get("message"))
                return {"roleKeys": [], "permsList": [], "deptIds": []}
            return data["data"]
        except httpx.HTTPError as e:
            logger.error("[OperatingCenterClient] load_user_permission HTTP 失败: %s", e)
            return {"roleKeys": [], "permsList": [], "deptIds": []}

    async def load_user_permission_batch(self, user_ids: list[int]) -> list[dict[str, Any]]:
        """批量加载用户权限"""
        try:
            resp = await self._client.post(
                f"{self.java_base_url}/internal/kb/permission/loadBatch",
                json={"userIds": user_ids},
            )
            resp.raise_for_status()
            data = resp.json()
            return data.get("data", [])
        except httpx.HTTPError as e:
            logger.error("[OperatingCenterClient] load_batch HTTP 失败: %s", e)
            return []

    async def invalidate_cache(self, user_id: int) -> None:
        """失效用户权限缓存（角色变更时调用）"""
        try:
            await self._client.post(
                f"{self.java_base_url}/internal/kb/permission/invalidate",
                json={"userId": user_id},
            )
        except httpx.HTTPError as e:
            logger.warning("[OperatingCenterClient] invalidate_cache 失败: %s", e)

    async def aclose(self) -> None:
        await self._client.aclose()