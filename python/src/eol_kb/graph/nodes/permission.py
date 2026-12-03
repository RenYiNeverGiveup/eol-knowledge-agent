"""Permission 节点 · ★ 权限过滤（核心差异化）。

Java 对照：java/src/main/java/net/acabridge/kb/graph/nodes/PermissionNode.java

关键设计：Python 端**不直接连 operating-center 数据库**，
所有权限调用都过 Java Feign（通过 HTTP 调 Java 端 /internal/kb/permission/load）。
"""
from __future__ import annotations

import logging
from typing import Any

from eol_kb.graph.state import KnowledgeState
from eol_kb.permission.client import OperatingCenterClient
from eol_kb.permission.filter import DocumentPermissionFilter

logger = logging.getLogger(__name__)


class PermissionNode:
    """权限过滤节点。

    设计取舍：权限过滤放在 Retriever 之后、Writer 之前。
    - 不放最前：Router 阶段不需要权限，节省时间
    - 不放最后：避免 LLM 算力浪费，且可能引用到不可见文档
    """

    def __init__(
        self,
        op_center_client: OperatingCenterClient,
        doc_filter: DocumentPermissionFilter,
    ):
        self.op_center_client = op_center_client
        self.doc_filter = doc_filter

    async def __call__(self, state: KnowledgeState) -> dict[str, Any]:
        user_id = state.get("user_id", 0)
        retrieved_docs = state.get("retrieved_docs", []) or []

        try:
            # 1. 通过 Java Feign 拉用户权限（HTTP 调用 Java 端 /internal/kb/permission/load）
            perm = await self.op_center_client.load_user_permission(user_id)
            user_role_keys = perm.get("roleKeys", [])
            user_perms = perm.get("permsList", [])
            user_dept_ids = perm.get("deptIds", [])

            # 2. 过滤召回文档
            filtered_docs = self.doc_filter.filter(
                user_dept_ids=user_dept_ids,
                user_perms=user_perms,
                docs=retrieved_docs,
            )

            logger.debug(
                "[PermissionNode] userId=%s 召回 %d → 过滤 %d 篇",
                user_id, len(retrieved_docs), len(filtered_docs),
            )

            return {
                "user_role_keys": user_role_keys,
                "user_perms": user_perms,
                "user_dept_ids": user_dept_ids,
                "filtered_docs": filtered_docs,
                "audit_log": [{
                    "node": "permission",
                    "userId": user_id,
                    "beforeCount": len(retrieved_docs),
                    "afterCount": len(filtered_docs),
                    "timestamp": __import__("time").time(),
                }],
            }
        except Exception as e:
            logger.error("[PermissionNode] 权限过滤异常，走宽松策略: %s", e)
            return {
                "filtered_docs": [
                    d for d in retrieved_docs
                    if (d.get("permission", {}) or {}).get("securityLevel") != "confidential"
                ],
            }