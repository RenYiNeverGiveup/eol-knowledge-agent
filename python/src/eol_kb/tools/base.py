"""Tool 抽象基类。

★ 设计原则：
- Tool = 名称 + 描述 + 参数 JSON Schema + 异步执行函数
- 与 OpenAI function-calling 协议 1:1 对齐（schema 直接喂给 LLM）
- Java 对照：net.acabridge.kb.tools.Tool
"""
from __future__ import annotations

import abc
from typing import Any, Awaitable, Callable


class Tool(abc.ABC):
    """Function Calling 工具抽象基类。

    Attributes:
        name: 工具唯一标识（用于 LLM 决策调用）
        description: 工具功能描述（喂给 LLM 让其判断何时调用）
        parameters: OpenAI function-calling 格式的 JSON Schema
    """

    name: str
    description: str
    parameters: dict[str, Any]

    @abc.abstractmethod
    async def run(self, **kwargs: Any) -> Any:
        """执行工具逻辑（子类实现）。"""
        raise NotImplementedError


class FunctionTool(Tool):
    """用普通 async 函数包装的 Tool（推荐用法）。"""

    def __init__(
        self,
        name: str,
        description: str,
        parameters: dict[str, Any],
        func: Callable[..., Awaitable[Any]],
    ):
        self.name = name
        self.description = description
        self.parameters = parameters
        self._func = func

    async def run(self, **kwargs: Any) -> Any:
        """调底层 async 函数。"""
        return await self._func(**kwargs)

    def __repr__(self) -> str:
        return f"<FunctionTool name={self.name!r}>"