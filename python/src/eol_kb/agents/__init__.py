"""多 Agent 范式模块。

★ 三大范式：
- run_react():        Thought → Action → Observation 循环（适合中等复杂任务）
- run_plan_execute(): Plan → Execute → Replan（适合复杂多步任务）
- 未来：Reflection / Tree-of-Thought 等

Java 对照：net.acabridge.kb.agents.*（同构实现）。
"""
from eol_kb.agents.base import AgentResult, AgentStep
from eol_kb.agents.plan_execute import PlanExecutor, PlanStep, run_plan_execute
from eol_kb.agents.react import run_react
from eol_kb.agents.registry import AgentRegistry, get_agent_registry

__all__ = [
    "AgentResult",
    "AgentStep",
    "PlanStep",
    "PlanExecutor",
    "run_react",
    "run_plan_execute",
    "AgentRegistry",
    "get_agent_registry",
]