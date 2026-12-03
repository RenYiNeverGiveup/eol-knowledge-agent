"""Agent Registry：统一注册 / 调度所有 Agent 范式。"""
from __future__ import annotations

import logging
from typing import Any, AsyncIterator, Optional

from langchain_openai import ChatOpenAI

from eol_kb.agents.base import AgentResult, AgentStep
from eol_kb.agents.plan_execute import run_plan_execute
from eol_kb.agents.react import run_react, stream_react
from eol_kb.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


class AgentRegistry:
    """Agent 调度中心：按 mode 选择 run_react / run_plan_execute。"""

    def __init__(self, llm: ChatOpenAI, registry: ToolRegistry):
        self._llm = llm
        self._registry = registry

    async def run(
        self,
        mode: str,
        query: str,
        history: Optional[list[dict[str, Any]]] = None,
        max_steps: int = 6,
    ) -> AgentResult:
        if mode == "react":
            return await run_react(query, self._llm, self._registry, history=history, max_steps=max_steps)
        elif mode == "plan_execute":
            return await run_plan_execute(query, self._llm, self._registry, history=history)
        else:
            raise ValueError(f"未知 Agent mode: {mode!r}（仅支持 react / plan_execute）")

    async def stream(self, mode: str, query: str, max_steps: int = 6) -> AsyncIterator[AgentStep]:
        if mode == "react":
            async for step in stream_react(query, self._llm, self._registry, max_steps=max_steps):
                yield step
        else:
            raise ValueError(f"stream 仅支持 react 模式（当前 mode={mode!r}）")


# 单例
_default_registry: AgentRegistry | None = None


def get_agent_registry(llm: ChatOpenAI, registry: ToolRegistry) -> AgentRegistry:
    global _default_registry
    if _default_registry is None:
        _default_registry = AgentRegistry(llm, registry)
    return _default_registry


def reset_agent_registry() -> None:
    global _default_registry
    _default_registry = None