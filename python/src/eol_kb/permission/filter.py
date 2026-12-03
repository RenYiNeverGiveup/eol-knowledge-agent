"""文档权限过滤器（Python 端实现）。

与 Java 端 DocumentFilter.java 同构，3 档权限判定逻辑完全一致。
"""
from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


class DocumentPermissionFilter:
    """★ 文档权限过滤器（核心差异化）

    权限判定 3 档（与 operating-center 的 RBAC 模型对齐）：
    - public：所有人都可见
    - internal：用户部门与文档可见部门有交集即可见
    - confidential：用户 perms 必须包含 requiredPerms 之一
    """

    def filter(
        self,
        user_dept_ids: list[int],
        user_perms: list[str],
        docs: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """过滤用户不可见文档"""
        if not docs:
            return []

        has_wildcard = "*:*:*" in user_perms
        user_dept_set = set(user_dept_ids or [])

        visible = []
        for doc in docs:
            perm = doc.get("permission", {}) or {}
            security_level = perm.get("securityLevel", "internal")

            # 1. 公开文档
            if security_level == "public":
                visible.append(doc)
                continue

            # 2. 机密文档：perms 必须包含所需权限
            if security_level == "confidential":
                if has_wildcard:
                    visible.append(doc)
                    continue
                required_perms = perm.get("requiredPerms", []) or []
                if any(p in user_perms for p in required_perms):
                    visible.append(doc)
                continue

            # 3. 内部文档：用户部门与可见部门有交集
            visible_dept_ids = perm.get("visibleDeptIds", []) or []
            if set(visible_dept_ids) & user_dept_set:
                visible.append(doc)

        logger.debug(
            "[DocumentPermissionFilter] 输入 %d 篇，输出 %d 篇",
            len(docs), len(visible),
        )
        return visible