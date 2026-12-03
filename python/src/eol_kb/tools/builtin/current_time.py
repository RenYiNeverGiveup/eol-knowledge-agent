"""内置工具 · 当前时间（current_time）。"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from eol_kb.tools.registry import ToolRegistry


def register(registry: ToolRegistry) -> None:
    """注册 current_time 工具。"""

    async def current_time(tz: str = "Asia/Shanghai") -> dict[str, Any]:
        """获取指定时区的当前时间。

        Args:
            tz: 时区名（如 Asia/Shanghai、UTC、America/New_York），默认 Asia/Shanghai

        Returns:
            {"tz": "...", "iso": "2026-09-23T14:30:00+08:00", "timestamp": 1695451800}
        """
        try:
            zone = ZoneInfo(tz)
        except ZoneInfoNotFoundError:
            zone = timezone.utc
            tz = "UTC"
        now = datetime.now(zone)
        return {
            "tz": tz,
            "iso": now.isoformat(),
            "timestamp": int(now.timestamp()),
            "weekday": now.strftime("%A"),
        }

    registry.tool()(current_time)