"""内置工具 · 天气查询（weather）。

★ 实现：mock（不接真实 API，生产对接和风天气 / OpenWeatherMap）。
★ 设计：演示 Agent 在 ReAct 中调用外部 API 的能力。
"""
from __future__ import annotations

import logging
from typing import Any

from eol_kb.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)

# mock 数据
_MOCK_WEATHER = {
    "北京": {"temp": 22, "weather": "晴", "humidity": 45, "wind": "北风 3 级"},
    "上海": {"temp": 26, "weather": "多云", "humidity": 65, "wind": "东风 2 级"},
    "广州": {"temp": 30, "weather": "雷阵雨", "humidity": 80, "wind": "南风 4 级"},
    "深圳": {"temp": 29, "weather": "多云转晴", "humidity": 70, "wind": "东南风 3 级"},
}


def register(registry: ToolRegistry) -> None:
    """注册 weather 工具。"""

    async def weather(city: str) -> dict[str, Any]:
        """查询指定城市的天气（mock 实现）。

        Args:
            city: 城市名（如 北京、上海、广州、深圳）

        Returns:
            {"city": "...", "temp": 22, "weather": "晴", ...}
        """
        city_clean = city.strip()
        data = _MOCK_WEATHER.get(city_clean)
        if data is None:
            # 兜底：返回默认值
            return {
                "city": city_clean,
                "temp": 20,
                "weather": "未知",
                "humidity": 50,
                "wind": "微风",
                "note": "mock 数据，仅支持 北京/上海/广州/深圳",
            }
        return {"city": city_clean, **data, "mock": True}

    registry.tool()(weather)