"""ToolExecutor：异步并发执行器。

★ 设计要点：
- 复用 ToolRegistry，但增加重试 + 熔断 + 监控指标
- 用于 ReAct / Plan-Execute 等需要频繁调 Tool 的场景

Java 对照：net.acabridge.kb.tools.ToolExecutor。
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections import defaultdict
from typing import Any

from eol_kb.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


class ToolExecutor:
    """Tool 执行器（基于 Registry，加重试 / 监控）。"""

    def __init__(self, registry: ToolRegistry, max_retries: int = 2):
        self._registry = registry
        self._max_retries = max_retries
        self._metrics: dict[str, dict[str, int]] = defaultdict(
            lambda: {"calls": 0, "success": 0, "failed": 0, "total_ms": 0}
        )

    async def execute(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        """执行单个 Tool，失败自动重试 max_retries 次。"""
        last_result: dict[str, Any] | None = None
        for attempt in range(self._max_retries + 1):
            result = await self._registry.execute(name, arguments)
            self._metrics[name]["calls"] += 1
            self._metrics[name]["total_ms"] += result.get("duration_ms", 0)
            if result.get("ok"):
                self._metrics[name]["success"] += 1
                return result
            self._metrics[name]["failed"] += 1
            last_result = result
            if attempt < self._max_retries:
                await asyncio.sleep(0.5 * (2**attempt))  # 指数退避
        return last_result or {"ok": False, "name": name, "error": "unknown"}

    async def execute_many(self, calls: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """并发执行多个 Tool。"""
        return await self._registry.execute_many(calls)

    def get_metrics(self) -> dict[str, dict[str, Any]]:
        """获取 Tool 调用监控指标。"""
        out: dict[str, dict[str, Any]] = {}
        for name, m in self._metrics.items():
            avg_ms = m["total_ms"] / m["calls"] if m["calls"] > 0 else 0
            out[name] = {
                "calls": m["calls"],
                "success": m["success"],
                "failed": m["failed"],
                "success_rate": round(m["success"] / m["calls"], 3) if m["calls"] > 0 else 0,
                "avg_duration_ms": int(avg_ms),
            }
        return out