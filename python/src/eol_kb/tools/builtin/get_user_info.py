"""内置工具 · 获取用户信息（get_user_info）。

★ 权限：依赖 operating-center（沿用 PermissionNode 单一权限入口设计）。
★ 缓存：复用 DocumentPermissionFilter 的 Redis 缓存。

Java 对照：net.acabridge.kb.tools.builtin.GetUserInfoTool。
"""
from __future__ import annotations

import logging
from typing import Any

from eol_kb.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


def register(registry: ToolRegistry, op_center_client=None) -> None:
    """注册 get_user_info 工具。"""

    async def get_user_info(user_id: int) -> dict[str, Any]:
        """获取指定用户的部门/角色/权限信息。

        Args:
            user_id: 用户 ID

        Returns:
            {"user_id": ..., "dept_ids": [...], "perms": [...], "role_keys": [...]}
        """
        if op_center_client is None:
            logger.warning("[get_user_info] op_center_client 未注入")
            return {"user_id": user_id, "error": "op_center 未配置"}

        try:
            perm = await op_center_client.load_user_permission(user_id)
            return {
                "user_id": user_id,
                "dept_ids": perm.get("deptIds", []),
                "perms": perm.get("perms", []),
                "role_keys": perm.get("roleKeys", []),
            }
        except Exception as e:
            logger.exception("[get_user_info] 失败: %s", e)
            return {"user_id": user_id, "error": str(e)}

    registry.tool()(get_user_info)