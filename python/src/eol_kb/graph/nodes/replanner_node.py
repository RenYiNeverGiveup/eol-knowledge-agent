"""Replanner Node：根据已完成步骤动态调整 plan。

★ 触发时机：Executor 执行完 N 步后（默认每 2 步 1 次）。
"""
from __future__ import annotations

import json
import logging
import re
from typing import Any

from langchain_core.messages import HumanMessage

from eol_kb.graph.state import KnowledgeState

logger = logging.getLogger(__name__)

REPLANNER_PROMPT = """你是 Replanner。根据已完成步骤的结果，调整剩余步骤。

★ 已完成：
{completed}

★ 剩余：
{remaining}

★ 输出 JSON：
{{"updated_plan": [...]}}

用户问题：{query}"""


class ReplannerNode:
    def __init__(self, llm, replan_interval: int = 2):
        self._llm = llm
        self._interval = replan_interval

    async def __call__(self, state: KnowledgeState) -> dict[str, Any]:
        plan = state.get("plan_steps") or []
        executed_count = sum(1 for s in plan if s.get("status") in ("done", "failed", "skipped"))

        # 只在达到 interval 时触发
        if executed_count == 0 or executed_count % self._interval != 0:
            return {}  # 不修改 state

        completed = [s for s in plan if s.get("status") in ("done", "failed", "skipped")]
        remaining = [s for s in plan if s.get("status") == "pending"]

        if not remaining:
            return {}

        prompt = REPLANNER_PROMPT.format(
            completed=json.dumps(completed, ensure_ascii=False, indent=2),
            remaining=json.dumps(remaining, ensure_ascii=False, indent=2),
            query=state.get("query", ""),
        )
        try:
            resp = await self._llm.ainvoke([HumanMessage(content=prompt)])
            text = resp.content if isinstance(resp.content, str) else str(resp.content)
            m = re.search(r"\{[\s\S]*\}", text)
            if not m:
                return {}
            data = json.loads(m.group(0))
            new_plan = data.get("updated_plan", plan)
            return {
                "plan_steps": new_plan,
                "replan_count": (state.get("replan_count") or 0) + 1,
                "audit_log": [{"node": "replanner", "executed_count": executed_count}],
            }
        except Exception as e:
            logger.warning("[ReplannerNode] 失败: %s", e)
            return {}