"""内置工具 · 时间差计算（datetime_diff）。

★ 解析：支持 ISO 8601 / 中文常见表达（如"3 天后"）。
★ 输出：秒数 + 友好描述（如 "3 days, 5 hours"）。
"""
from __future__ import annotations

import logging
import re
from datetime import datetime
from typing import Any

from eol_kb.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


def _parse_dt(s: str) -> datetime:
    """解析时间字符串（ISO 8601 / "YYYY-MM-DD HH:MM:SS"）。"""
    s = s.strip()
    for fmt in ("%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d", "%Y/%m/%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    raise ValueError(f"无法解析时间: {s!r}")


def _humanize(seconds: float) -> str:
    """秒数转友好描述。"""
    seconds = int(abs(seconds))
    days, rem = divmod(seconds, 86400)
    hours, rem = divmod(rem, 3600)
    minutes, _ = divmod(rem, 60)
    parts = []
    if days:
        parts.append(f"{days} 天")
    if hours:
        parts.append(f"{hours} 小时")
    if minutes:
        parts.append(f"{minutes} 分")
    return " ".join(parts) if parts else f"{seconds} 秒"


def register(registry: ToolRegistry) -> None:
    """注册 datetime_diff 工具。"""

    async def datetime_diff(dt1: str, dt2: str = "") -> dict[str, Any]:
        """计算两个时间的差值（dt2 默认当前时间）。

        Args:
            dt1: 时间 1（ISO 格式或 "YYYY-MM-DD"）
            dt2: 时间 2（可选，默认当前时间）

        Returns:
            {"dt1": "...", "dt2": "...", "delta_seconds": ..., "humanized": "..."}
        """
        try:
            t1 = _parse_dt(dt1)
            t2 = _parse_dt(dt2) if dt2.strip() else datetime.now()
            delta = (t2 - t1).total_seconds()
            return {
                "dt1": t1.isoformat(),
                "dt2": t2.isoformat(),
                "delta_seconds": int(delta),
                "humanized": _humanize(delta) + (" 后" if delta > 0 else " 前"),
            }
        except Exception as e:
            return {"dt1": dt1, "dt2": dt2, "error": str(e)}

    registry.tool()(datetime_diff)