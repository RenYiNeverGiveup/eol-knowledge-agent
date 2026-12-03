"""内置工具 · SQL 查询（sql_query）。

★ 安全：只允许 SELECT，禁止 DROP/DELETE/UPDATE/INSERT。
★ 实现：mock（不连真实 DB，生产对接 aiomysql 池）。
"""
from __future__ import annotations

import logging
import re
from typing import Any

from eol_kb.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)

_FORBIDDEN = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|TRUNCATE|ALTER|CREATE|GRANT|REVOKE)\b",
    re.IGNORECASE,
)


def register(registry: ToolRegistry, audit_service=None) -> None:
    """注册 sql_query 工具。"""

    async def sql_query(sql: str, db: str = "kb") -> dict[str, Any]:
        """执行 SQL 查询（mock，只允许 SELECT 受控查询）。

        Args:
            sql: SQL 语句（必须以 SELECT 开头）
            db: 数据库名（默认 kb）

        Returns:
            {"sql": "...", "rows": [...], "row_count": N}
        """
        sql_clean = sql.strip().rstrip(";")

        if _FORBIDDEN.search(sql_clean):
            return {"sql": sql_clean, "error": "仅允许 SELECT 查询"}

        if not re.match(r"^\s*SELECT\b", sql_clean, re.IGNORECASE):
            return {"sql": sql_clean, "error": "SQL 必须以 SELECT 开头"}

        # 审计记录
        if audit_service is not None:
            try:
                await audit_service.write(
                    {"tool": "sql_query", "db": db, "sql": sql_clean[:200]}
                )
            except Exception as e:
                logger.warning("[sql_query] 审计失败: %s", e)

        # mock 返回（生产环境调 aiomysql.execute(sql)）
        return {
            "sql": sql_clean,
            "db": db,
            "rows": [{"mock_col_1": "value_1", "mock_col_2": "value_2"}],
            "row_count": 1,
            "mock": True,
            "note": "生产环境替换为真实 aiomysql 查询",
        }

    registry.tool()(sql_query)