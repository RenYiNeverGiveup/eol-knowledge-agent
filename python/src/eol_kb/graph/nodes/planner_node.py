"""Planner Node：Plan-Execute 的第一阶段（生成 plan）。

★ LangGraph 集成：plan 存在 state["plan_steps"]，由后续 Executor 节点消费。
"""
from __future__ import annotations

import logging
from typing import Any

from langchain_core.messages import HumanMessage

from eol_kb.graph.state import KnowledgeState

logger = logging.getLogger(__name__)

PLANNER_PROMPT = """你是 Plan-Execute Agent 的 Planner。

★ 任务：把用户问题拆解成 3-6 个可执行步骤。

★ 输出格式（严格 JSON）：
{{
  "plan": [
    {{"idx": 1, "goal": "...", "tool": "工具名或null", "args": {{}}, "depends_on": []}},
    ...
  ]
}}

★ 可用工具：
{tool_descriptions}

用户问题：{query}"""


class PlannerNode:
    def __init__(self, llm, registry):
        self._llm = llm
        self._registry = registry

    async def __call__(self, state: KnowledgeState) -> dict[str, Any]:
        query = state.get("query", "")
        tool_desc = "\n".join(
            f"- {s['function']['name']}: {s['function']['description']}"
            for s in self._registry.list_schemas()
        )
        prompt = PLANNER_PROMPT.format(tool_descriptions=tool_desc, query=query)
        try:
            import json
            import re

            resp = await self._llm.ainvoke([HumanMessage(content=prompt)])
            text = resp.content if isinstance(resp.content, str) else str(resp.content)
            m = re.search(r"\{[\s\S]*\}", text)
            if not m:
                return {"plan_steps": [], "plan_error": "planner 输出无 JSON"}
            data = json.loads(m.group(0))
            plan = data.get("plan", [])
            for s in plan:
                s.setdefault("status", "pending")
                s.setdefault("depends_on", [])
                s.setdefault("args", {})
            return {
                "plan_steps": plan,
                "audit_log": [{"node": "planner", "plan_size": len(plan)}],
            }
        except Exception as e:
            logger.exception("[PlannerNode] 失败: %s", e)
            return {"plan_steps": [], "plan_error": str(e)}