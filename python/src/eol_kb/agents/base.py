"""Agent 共享数据结构：AgentStep / AgentResult。"""
from __future__ import annotations

from typing import Any, Literal, TypedDict


class AgentStep(TypedDict, total=False):
    """Agent 单步执行记录。

    对应 ReAct 的 (Thought, Action, Observation) 三件套。
    """

    step: int
    thought: str
    action_name: str
    action_args: dict[str, Any]
    observation: Any
    ts: int
    error: str


class AgentResult(TypedDict, total=False):
    """Agent 最终结果。"""

    final_answer: str
    history: list[AgentStep]
    visited_actions: list[str]  # 仅 action_name 列表，便于循环检测
    success: bool
    error: str
    duration_ms: int
    total_steps: int
    agent_mode: Literal["react", "plan_execute"]