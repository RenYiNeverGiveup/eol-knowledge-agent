"""ReAct Node：把 ReAct Agent 包装成 LangGraph 节点。

★ 与 LangGraph 集成：
- state 字段：新增 visited_actions (list[str])、agent_history (list[AgentStep])
- 节点输入：state.query, state.chat_history, state.user_id
- 节点输出：state.answer, state.agent_history, state.visited_actions

Java 对照：net.acabridge.kb.graph.nodes.ReactNode。
"""
from __future__ import annotations

import logging
from typing import Any

from eol_kb.agents.react import run_react
from eol_kb.graph.state import KnowledgeState
from eol_kb.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


class ReactNode:
    """ReAct Agent 节点（包成 LangGraph Node）。"""

    def __init__(
        self,
        llm,
        registry: ToolRegistry,
        max_steps: int = 6,
        loop_threshold: int = 3,
    ):
        self._llm = llm
        self._registry = registry
        self._max_steps = max_steps
        self._loop_threshold = loop_threshold

    async def __call__(self, state: KnowledgeState) -> dict[str, Any]:
        query = state.get("query", "")
        history = state.get("chat_history") or []
        try:
            result = await run_react(
                query=query,
                llm=self._llm,
                registry=self._registry,
                history=history,
                max_steps=self._max_steps,
                loop_threshold=self._loop_threshold,
            )
            return {
                "answer": result["final_answer"],
                "agent_history": result["history"],
                "visited_actions": result["visited_actions"],
                "agent_mode": "react",
                "audit_log": [
                    {
                        "node": "react",
                        "total_steps": result["total_steps"],
                        "success": result["success"],
                        "duration_ms": result["duration_ms"],
                        "agent_mode": "react",
                    }
                ],
            }
        except Exception as e:
            logger.exception("[ReactNode] 失败: %s", e)
            return {
                "answer": f"ReAct 执行异常: {e}",
                "agent_mode": "react",
                "audit_log": [{"node": "react", "error": str(e)}],
            }