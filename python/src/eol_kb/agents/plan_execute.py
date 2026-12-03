"""Plan-Execute Agent：先规划，再逐步执行，必要时重规划。

★ 三阶段：
1. Planner: LLM 生成 list[PlanStep]，每步 {idx, goal, status, depends_on}
2. Executor: 按 idx 顺序执行 pending 步骤（依赖 depends_on），结果写回
3. Replanner: 每 2 步或失败时调 LLM，根据已完成 result 重写 plan

★ 优势：
- 适合多步复杂任务（vs ReAct 容易陷入循环）
- 用户可看到完整 plan（透明性）
- 重规划让 Agent 应对意外失败

Java 对照：net.acabridge.kb.agents.PlanExecuteAgent。
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import Any, Literal, Optional, TypedDict

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from eol_kb.agents.base import AgentResult, AgentStep
from eol_kb.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


class PlanStep(TypedDict, total=False):
    """计划中的单个步骤。"""

    idx: int
    goal: str  # 步骤目标（人类可读）
    tool: str  # 计划使用的工具名
    args: dict[str, Any]
    status: Literal["pending", "running", "done", "failed", "skipped"]
    result: Any
    depends_on: list[int]  # 依赖的前置步骤 idx


PLANNER_PROMPT = """你是 Plan-Execute Agent 的 Planner。

★ 任务：把用户问题拆解成可执行的步骤列表。

★ 输出格式（严格 JSON，不要其他内容）：
{{
  "plan": [
    {{
      "idx": 1,
      "goal": "步骤描述",
      "tool": "工具名（可选，无工具填 null）",
      "args": {{}},
      "depends_on": []
    }},
    ...
  ]
}}

★ 可用工具：
{tool_descriptions}

★ 原则：
- 步骤数控制在 3-6 步
- 每步聚焦一个明确目标
- depends_on 标识步骤依赖（默认空数组）
- tool/args 可选；如果是纯推理步骤可填 null

用户问题：{query}"""

REPLANNER_PROMPT = """你是 Plan-Execute Agent 的 Replanner。

★ 任务：根据已完成步骤的结果，决定如何调整剩余步骤。

★ 当前已完成：
{completed}

★ 当前剩余步骤：
{remaining}

★ 输出格式（严格 JSON）：
{{
  "updated_plan": [
    {{"idx": ..., "goal": "...", "tool": "...", "args": {{}}, "status": "..."}},
    ...
  ]
}}

★ 操作：
- 已成功的步骤 status 填 "done"，保留 result
- 因依赖变化或失败可标 "skipped"
- 需要新增步骤就追加（idx 自增）
- 仅返回需要保留/修改的步骤

用户原始问题：{query}"""


class PlanExecutor:
    """Plan-Execute Agent 主类。"""

    def __init__(
        self,
        llm: ChatOpenAI,
        registry: ToolRegistry,
        max_steps: int = 8,
        replan_interval: int = 2,
    ):
        self._llm = llm
        self._registry = registry
        self._max_steps = max_steps
        self._replan_interval = replan_interval

    async def run(
        self,
        query: str,
        history: Optional[list[dict[str, Any]]] = None,
    ) -> AgentResult:
        """执行 Plan-Execute 循环。"""
        started = time.time()
        steps_log: list[AgentStep] = []
        visited_actions: list[str] = []

        # 1. Planner
        tool_desc = "\n".join(
            f"- {s['function']['name']}: {s['function']['description']}"
            for s in self._registry.list_schemas()
        )
        plan = await self._plan(query, tool_desc)
        if not plan:
            return {
                "final_answer": "Agent 规划失败：无法生成有效计划。",
                "history": [],
                "visited_actions": [],
                "success": False,
                "error": "planner_failed",
                "duration_ms": int((time.time() - started) * 1000),
                "total_steps": 0,
                "agent_mode": "plan_execute",
            }

        # 2. Execute + Replan 循环
        plan_steps: list[PlanStep] = plan
        executed_count = 0
        replan_count = 0
        last_error = None

        while True:
            # 找出下一个 pending 步骤
            next_step = self._next_pending(plan_steps)
            if next_step is None:
                # 所有步骤都 done / skipped
                break

            # 检查依赖
            if not self._deps_satisfied(next_step, plan_steps):
                next_step["status"] = "skipped"
                continue

            # 执行
            next_step["status"] = "running"
            if next_step.get("tool"):
                result = await self._registry.execute(
                    next_step["tool"], next_step.get("args") or {}
                )
                next_step["result"] = result
                visited_actions.append(next_step["tool"])
                if not result.get("ok"):
                    next_step["status"] = "failed"
                    last_error = result.get("error", "tool failed")
                else:
                    next_step["status"] = "done"
            else:
                # 纯推理步骤：调 LLM 写入 goal 描述作为 result
                next_step["status"] = "done"
                next_step["result"] = {"note": f"reasoning step: {next_step['goal']}"}

            step_log: AgentStep = {
                "step": executed_count + 1,
                "thought": next_step["goal"],
                "action_name": next_step.get("tool") or "reasoning",
                "action_args": next_step.get("args") or {},
                "observation": next_step.get("result"),
                "ts": int(time.time() * 1000),
                "error": last_error if next_step["status"] == "failed" else None,
            }
            steps_log.append(step_log)
            executed_count += 1

            # ★ 触发 Replan
            if executed_count % self._replan_interval == 0 and executed_count < len(plan_steps):
                new_plan = await self._replan(query, plan_steps, tool_desc)
                if new_plan:
                    plan_steps = new_plan
                    replan_count += 1

            # 终止条件
            if executed_count >= self._max_steps:
                logger.warning("[PlanExecutor] 达到 max_steps=%d，终止", self._max_steps)
                break

        # 3. 汇总生成 Final Answer
        final_answer = await self._summarize(query, plan_steps, last_error)

        return {
            "final_answer": final_answer,
            "history": steps_log,
            "visited_actions": visited_actions,
            "success": all(s.get("status") in ("done", "skipped") for s in plan_steps),
            "duration_ms": int((time.time() - started) * 1000),
            "total_steps": executed_count,
            "agent_mode": "plan_execute",
            "replan_count": replan_count,
            "plan_steps": plan_steps,
        }

    # ===== 内部方法 =====
    async def _plan(self, query: str, tool_desc: str) -> list[PlanStep]:
        """Planner：生成初始 plan。"""
        prompt = PLANNER_PROMPT.format(tool_descriptions=tool_desc, query=query)
        try:
            resp = await self._llm.ainvoke([HumanMessage(content=prompt)])
            text = resp.text if hasattr(resp, "text") else resp.content
            text = text if isinstance(text, str) else str(text)
            # 提取 JSON
            m = re.search(r"\{[\s\S]*\}", text)
            if not m:
                logger.warning("[PlanExecutor] Planner 输出无 JSON: %s", text[:200])
                return []
            data = json.loads(m.group(0))
            plan = data.get("plan", [])
            for s in plan:
                s.setdefault("status", "pending")
                s.setdefault("depends_on", [])
                s.setdefault("args", {})
            return plan
        except Exception as e:
            logger.exception("[PlanExecutor] Planner 失败: %s", e)
            return []

    async def _replan(
        self, query: str, current_plan: list[PlanStep], tool_desc: str
    ) -> list[PlanStep] | None:
        """Replanner：动态调整 plan。"""
        completed = [
            s for s in current_plan if s.get("status") in ("done", "failed", "skipped")
        ]
        remaining = [s for s in current_plan if s.get("status") == "pending"]

        prompt = REPLANNER_PROMPT.format(
            completed=json.dumps(completed, ensure_ascii=False, indent=2),
            remaining=json.dumps(remaining, ensure_ascii=False, indent=2),
            query=query,
        )
        try:
            resp = await self._llm.ainvoke([HumanMessage(content=prompt)])
            text = resp.text if hasattr(resp, "text") else resp.content
            text = text if isinstance(text, str) else str(text)
            m = re.search(r"\{[\s\S]*\}", text)
            if not m:
                return None
            data = json.loads(m.group(0))
            return data.get("updated_plan", current_plan)
        except Exception as e:
            logger.warning("[PlanExecutor] Replanner 失败: %s", e)
            return None

    @staticmethod
    def _next_pending(plan: list[PlanStep]) -> PlanStep | None:
        for s in plan:
            if s.get("status") == "pending":
                return s
        return None

    @staticmethod
    def _deps_satisfied(step: PlanStep, plan: list[PlanStep]) -> bool:
        deps = step.get("depends_on") or []
        if not deps:
            return True
        idx_to_status = {s.get("idx"): s.get("status") for s in plan}
        return all(idx_to_status.get(d) == "done" for d in deps)

    async def _summarize(
        self, query: str, plan: list[PlanStep], last_error: Optional[str]
    ) -> str:
        """把 plan 执行结果汇总成最终答案。"""
        summary_lines = [f"任务：{query}", "", "执行结果："]
        for s in plan:
            status = s.get("status", "?")
            goal = s.get("goal", "")
            icon = {"done": "✓", "failed": "✗", "skipped": "⏭", "pending": "○"}.get(status, "?")
            summary_lines.append(f"{icon} [{status}] {goal}")
            if s.get("result") and status == "done":
                res = s["result"]
                if isinstance(res, dict):
                    if "result" in res:
                        summary_lines.append(f"    → {res['result']}")
                    elif "docs" in res:
                        summary_lines.append(f"    → 检索到 {len(res['docs'])} 条结果")

        prompt = (
            "你是一个汇总助手。基于以下执行结果，用自然语言回答用户。"
            "不要编造，仅基于已给信息：\n\n"
            + "\n".join(summary_lines)
        )
        try:
            resp = await self._llm.ainvoke([HumanMessage(content=prompt)])
            return resp.content if isinstance(resp.content, str) else str(resp.content)
        except Exception:
            return "\n".join(summary_lines)


async def run_plan_execute(
    query: str,
    llm: ChatOpenAI,
    registry: ToolRegistry,
    history: Optional[list[dict[str, Any]]] = None,
    max_steps: int = 8,
    replan_interval: int = 2,
) -> AgentResult:
    """便捷函数：直接调用 Plan-Execute Agent。

    Java 对照：net.acabridge.kb.agents.PlanExecuteAgent.run()。
    """
    agent = PlanExecutor(
        llm=llm, registry=registry, max_steps=max_steps, replan_interval=replan_interval
    )
    return await agent.run(query, history=history)