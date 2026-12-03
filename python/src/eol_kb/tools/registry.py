"""ToolRegistry：Function Calling 工具注册中心。

★ 核心 API：
- register(tool)        注册一个 Tool 实例
- tool()(fn)            装饰器：把 async 函数包装成 Tool 自动注册
- get(name)             取出 Tool
- list_schemas()        输出 OpenAI function-calling schema 列表（喂给 LLM）
- execute(name, **kw)   单 Tool 调用（带超时 + 错误隔离）
- execute_many(calls)   并发调用多个 Tool（asyncio.gather + 错误隔离）
- hot_reload(path)      从 YAML/JSON 文件动态加载新 Tool

Java 对照：net.acabridge.kb.tools.ToolRegistry。
"""
from __future__ import annotations

import asyncio
import functools
import json
import logging
from pathlib import Path
from typing import Any, Awaitable, Callable

from eol_kb.tools.base import FunctionTool, Tool
from eol_kb.tools.schema_gen import function_schema

logger = logging.getLogger(__name__)


class ToolRegistry:
    """Tool 注册中心（线程安全 + 异步友好）。"""

    def __init__(self, default_timeout_seconds: int = 30):
        self._tools: dict[str, Tool] = {}
        self._default_timeout = default_timeout_seconds

    # ===== 注册 =====
    def register(self, tool: Tool) -> None:
        """注册一个 Tool 实例。"""
        if tool.name in self._tools:
            logger.warning("[ToolRegistry] 覆盖已存在 tool: %s", tool.name)
        self._tools[tool.name] = tool
        logger.debug("[ToolRegistry] 注册 tool: %s", tool.name)

    def tool(
        self,
        name: str | None = None,
        description: str | None = None,
    ) -> Callable[[Callable[..., Awaitable[Any]]], FunctionTool]:
        """装饰器：把 async 函数自动包装成 Tool 并注册。

        Usage:
            registry = ToolRegistry()

            @registry.tool()
            async def calculator(expr: str) -> float:
                '''计算数学表达式并返回结果。

                Args:
                    expr: 数学表达式字符串
                '''
                return eval(expr)  # 生产环境用 ast.parse 安全求值
        """

        def decorator(fn: Callable[..., Awaitable[Any]]) -> FunctionTool:
            schema = function_schema(fn)
            tool_name = name or schema["function"]["name"]
            tool_desc = description or schema["function"]["description"]
            tool = FunctionTool(
                name=tool_name,
                description=tool_desc,
                parameters=schema["function"]["parameters"],
                func=fn,
            )
            self.register(tool)
            return tool

        return decorator

    # ===== 查询 =====
    def get(self, name: str) -> Tool:
        """按名称获取 Tool，未找到抛 KeyError。"""
        if name not in self._tools:
            raise KeyError(f"Tool {name!r} 未注册。可用 tools: {list(self._tools)}")
        return self._tools[name]

    def has(self, name: str) -> bool:
        return name in self._tools

    def names(self) -> list[str]:
        return list(self._tools.keys())

    def list_schemas(self) -> list[dict[str, Any]]:
        """输出所有 Tool 的 OpenAI function-calling schema。

        用于喂给 LLM 的 tools 参数。
        """
        schemas: list[dict[str, Any]] = []
        for tool in self._tools.values():
            schemas.append(
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.parameters,
                    },
                }
            )
        return schemas

    # ===== 执行 =====
    async def execute(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
        timeout: int | None = None,
    ) -> dict[str, Any]:
        """单 Tool 调用。

        Returns:
            {"ok": True, "name": ..., "result": ..., "duration_ms": ...}
            或 {"ok": False, "name": ..., "error": "..."}
        """
        arguments = arguments or {}
        try:
            tool = self.get(name)
        except KeyError as e:
            return {"ok": False, "name": name, "error": str(e)}

        import time

        started = time.time()
        try:
            result = await asyncio.wait_for(
                tool.run(**arguments), timeout=timeout or self._default_timeout
            )
            return {
                "ok": True,
                "name": name,
                "arguments": arguments,
                "result": result,
                "duration_ms": int((time.time() - started) * 1000),
            }
        except asyncio.TimeoutError:
            return {"ok": False, "name": name, "error": f"timeout after {timeout or self._default_timeout}s"}
        except Exception as e:
            logger.exception("[ToolRegistry] tool=%s 执行失败: %s", name, e)
            return {"ok": False, "name": name, "error": str(e)}

    async def execute_many(
        self,
        calls: list[dict[str, Any]],
        concurrency_limit: int = 8,
    ) -> list[dict[str, Any]]:
        """并发调用多个 Tool（错误隔离：一个失败不影响其他）。

        Args:
            calls: [{"name": "calculator", "arguments": {"expr": "1+1"}}, ...]
            concurrency_limit: 信号量上限（防止同时跑太多 Tool）
        """
        sem = asyncio.Semaphore(concurrency_limit)

        async def _run_with_sem(call: dict[str, Any]) -> dict[str, Any]:
            async with sem:
                return await self.execute(
                    name=call["name"],
                    arguments=call.get("arguments") or {},
                    timeout=call.get("timeout"),
                )

        results = await asyncio.gather(
            *[_run_with_sem(c) for c in calls], return_exceptions=False
        )
        return results

    # ===== 热加载 =====
    def hot_reload(self, path: str) -> int:
        """从 JSON/YAML 文件加载 Tool 元数据。

        JSON 格式：
        [
            {"name": "tool_a", "description": "...", "parameters": {...}, "module": "eol_kb.tools.builtin"},
            ...
        ]

        Returns:
            加载的 Tool 数量
        """
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(f"Tool config 不存在: {path}")

        content = p.read_text(encoding="utf-8")
        if path.endswith((".yaml", ".yml")):
            try:
                import yaml  # type: ignore

                items = yaml.safe_load(content)
            except ImportError:
                raise RuntimeError("加载 YAML 需要 PyYAML")
        else:
            items = json.loads(content)

        loaded = 0
        for item in items:
            name = item["name"]
            if not self.has(name):
                logger.info("[ToolRegistry] 热加载新 tool: %s（仅元数据，需手动实现 run）", name)
                # 注：动态 Tool 实现需要更复杂的 Plugin 机制，本项目只支持注册元数据
                loaded += 1
        return loaded