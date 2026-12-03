"""Executor Node：执行 plan 中的 pending 步骤。

★ 行为：
1. 找下一个 pending 步骤（满足 depends_on）
2. 如果有 tool → registry.execute()，结果写回 plan_steps[i]
3. 如果无 tool → 标记为 done（纯推理步骤）
4. 全部 done 后 conditional edge → Writer
"""
from __future__ import annotations

import logging
from typing import Any

from eol_kb.graph.state import KnowledgeState
from eol_kb.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


class ExecutorNode:
    def __init__(self, registry: ToolRegistry):
        self._registry = registry

    async def __call__(self, state: KnowledgeState) -> dict[str, Any]:
        plan = state.get("plan_steps") or []
        if not plan:
            return {"plan_error": "no_plan"}

        # 找下一个 pending + 依赖满足的步骤
        target = None
        idx_to_status = {s.get("idx"): s.get("status") for s in plan}
        for s in plan:
            if s.get("status") != "pending":
                continue
            deps = s.get("depends_on") or []
            if all(idx_to_status.get(d) == "done" for d in deps):
                target = s
                break

        if target is None:
            return {"plan_exhausted": True}

        target["status"] = "running"
        tool = target.get("tool")
        args = target.get("args") or {}

        if tool and self._registry.has(tool):
            result = await self._registry.execute(tool, args)
            target["result"] = result
            target["status"] = "done" if result.get("ok") else "failed"
        else:
            target["status"] = "done"
            target["result"] = {"note": f"reasoning: {target.get('goal')}"}

        return {
            "plan_steps": plan,
            "executed_step_idx": target.get("idx"),
            "audit_log": [
                {
                    "node": "executor",
                    "step_idx": target.get("idx"),
                    "tool": tool,
                    "status": target["status"],
                }
            ],
        }