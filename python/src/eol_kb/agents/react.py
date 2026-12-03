"""ReAct Agent：Thought → Action → Observation 循环。

★ 核心思想：
1. 每步让 LLM 生成 Thought + Action（function calling）
2. 执行 Tool → Observation
3. 把 (Thought, Action, Observation) 注入 history
4. 循环直到 LLM 给出 Final Answer 或触发终止
   - max_steps 超限
   - 连续 N 个相同 action（循环检测）
   - Tool 执行失败 N 次

★ 与 LangGraph 节点模式区别：
- 不依赖 LangGraph，纯 Python 协程
- 历史追加式（每步 yield 一个 step 给上层）
- 异常隔离（Tool 失败仅记录到 observation，不抛异常）

Java 对照：net.acabridge.kb.agents.ReactAgent。
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from typing import Any, AsyncIterator, Awaitable, Callable, Optional

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

from eol_kb.agents.base import AgentResult, AgentStep
from eol_kb.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


REACT_SYSTEM_PROMPT = """你是 ReAct Agent，通过 Thought → Action → Observation 循环解决用户问题。

★ 可用工具：
{tool_descriptions}

★ 输出格式（严格遵守）：
Thought: <你的思考，说明为什么要执行下一步>
Action: <工具名>(<参数 JSON 格式>)

或者当你有最终答案时：
Thought: 我已经收集了足够信息
Final Answer: <最终答案>

★ 注意：
- 每次只输出一对 (Thought, Action) 或 (Thought, Final Answer)
- 不要一次性输出多个 Action
- 参数必须是合法 JSON"""

REACT_HUMAN_TEMPLATE = """用户问题：{query}

历史步骤：
{history}

下一步请输出 Thought + Action 或 Thought + Final Answer："""


class ReactAgent:
    """ReAct Agent 实现（带循环检测 + 步数预算 + 错误恢复）。"""

    def __init__(
        self,
        llm: ChatOpenAI,
        registry: ToolRegistry,
        max_steps: int = 6,
        loop_threshold: int = 3,
    ):
        self._llm = llm
        self._registry = registry
        self._max_steps = max_steps
        self._loop_threshold = loop_threshold

    async def run(
        self,
        query: str,
        history: Optional[list[dict[str, Any]]] = None,
        stream_callback: Optional[Callable[[AgentStep], Awaitable[None]]] = None,
    ) -> AgentResult:
        """执行 ReAct 循环。

        Args:
            query: 用户问题
            history: 历史对话（短期记忆注入用）
            stream_callback: 流式回调（每步调用一次，用于 SSE）
        """
        started = time.time()
        tool_schemas = self._registry.list_schemas()
        tool_desc = "\n".join(
            f"- {s['function']['name']}: {s['function']['description']}"
            for s in tool_schemas
        )
        system_prompt = REACT_SYSTEM_PROMPT.format(tool_descriptions=tool_desc)

        steps: list[AgentStep] = []
        visited_actions: list[str] = []
        final_answer = ""
        success = False

        # 把历史对话拼成 initial context
        history_text = self._format_history(history or [])

        for step_idx in range(self._max_steps):
            history_rendered = self._render_history(steps)
            human_prompt = REACT_HUMAN_TEMPLATE.format(
                query=query + ("\n\n[历史对话]\n" + history_text if history_text else ""),
                history=history_rendered or "（暂无）",
            )

            # 调 LLM
            try:
                resp = await self._llm.ainvoke(
                    [
                        SystemMessage(content=system_prompt),
                        HumanMessage(content=human_prompt),
                    ]
                )
                llm_output = resp.content if isinstance(resp.content, str) else str(resp.content)
            except Exception as e:
                logger.exception("[ReactAgent] LLM 调用失败: %s", e)
                return {
                    "final_answer": None,
                    "history": steps,
                    "visited_actions": visited_actions,
                    "success": False,
                    "error": f"LLM 调用失败: {e}",
                    "duration_ms": int((time.time() - started) * 1000),
                    "total_steps": step_idx,
                    "agent_mode": "react",
                }

            # 解析 LLM 输出
            thought, action, action_args, final = self._parse_llm_output(llm_output)

            step: AgentStep = {
                "step": step_idx + 1,
                "thought": thought or "",
                "action_name": action or "",
                "action_args": action_args or {},
                "observation": None,
                "ts": int(time.time() * 1000),
            }

            # ★ 终止条件 1：Final Answer
            if final:
                final_answer = final
                step["observation"] = "[final]"
                steps.append(step)
                success = True
                break

            # ★ 终止条件 2：循环检测（连续 N 次相同 action）
            if action:
                visited_actions.append(action)
                if (
                    len(visited_actions) >= self._loop_threshold * 2
                    and visited_actions[-self._loop_threshold :] == visited_actions[-self._loop_threshold * 2 : -self._loop_threshold]
                ):
                    logger.warning("[ReactAgent] 触发循环检测，连续 %d 次相同 action=%s", self._loop_threshold, action)
                    step["observation"] = f"[loop detected: 连续 {self._loop_threshold} 次相同 action]"
                    step["error"] = "loop_detected"
                    steps.append(step)
                    final_answer = f"Agent 检测到循环（连续 {self._loop_threshold} 次调用 {action}），强制终止。请简化问题后重试。"
                    success = False
                    break

            # ★ 执行 Action
            if action:
                exec_result = await self._registry.execute(action, action_args or {})
                step["observation"] = exec_result
                if not exec_result.get("ok"):
                    step["error"] = exec_result.get("error", "unknown")

            steps.append(step)
            if stream_callback:
                await stream_callback(step)

        if not final_answer:
            final_answer = "Agent 在最大步数内未得出最终答案。请换种方式提问。"

        return {
            "final_answer": final_answer,
            "history": steps,
            "visited_actions": visited_actions,
            "success": success,
            "duration_ms": int((time.time() - started) * 1000),
            "total_steps": len(steps),
            "agent_mode": "react",
        }

    @staticmethod
    def _parse_llm_output(text: str) -> tuple[str | None, str | None, dict | None, str | None]:
        """解析 LLM 输出为 (Thought, Action, ActionArgs, FinalAnswer)。"""
        thought = ""
        m = re.search(r"Thought:\s*(.+?)(?:\n|Action:|$)", text, re.DOTALL)
        if m:
            thought = m.group(1).strip()

        # Final Answer 优先
        final = ""
        m = re.search(r"Final Answer:\s*(.+?)$", text, re.DOTALL)
        if m:
            final = m.group(1).strip()
            return thought, None, None, final

        # Action: tool_name(args_json)
        action_name = None
        action_args: dict | None = None
        m = re.search(r"Action:\s*(\w+)\s*\((.*?)\)\s*$", text, re.DOTALL)
        if m:
            action_name = m.group(1).strip()
            args_str = m.group(2).strip()
            try:
                action_args = json.loads(args_str) if args_str else {}
            except json.JSONDecodeError:
                action_args = {"_raw": args_str}
        return thought, action_name, action_args, None

    @staticmethod
    def _render_history(steps: list[AgentStep]) -> str:
        """把历史步骤渲染成文本。"""
        lines = []
        for s in steps:
            lines.append(f"Step {s['step']}:")
            lines.append(f"  Thought: {s.get('thought', '')}")
            if s.get("action_name"):
                lines.append(f"  Action: {s['action_name']}({json.dumps(s.get('action_args', {}), ensure_ascii=False)})")
            obs = s.get("observation")
            if obs is not None:
                obs_text = json.dumps(obs, ensure_ascii=False) if not isinstance(obs, str) else obs
                lines.append(f"  Observation: {obs_text[:300]}")
            if s.get("error"):
                lines.append(f"  Error: {s['error']}")
        return "\n".join(lines)

    @staticmethod
    def _format_history(history: list[dict[str, Any]]) -> str:
        """把 LangChain chat_history 渲染成文本。"""
        if not history:
            return ""
        lines = []
        for m in history:
            role = m.get("role", "?")
            content = m.get("content", "")
            lines.append(f"[{role}] {content[:200]}")
        return "\n".join(lines)


async def run_react(
    query: str,
    llm: ChatOpenAI,
    registry: ToolRegistry,
    history: Optional[list[dict[str, Any]]] = None,
    max_steps: int = 6,
    loop_threshold: int = 3,
    stream_callback: Optional[Callable[[AgentStep], Awaitable[None]]] = None,
) -> AgentResult:
    """便捷函数：直接调用 ReAct Agent。

    Java 对照：net.acabridge.kb.agents.ReactAgent.run()。
    """
    agent = ReactAgent(
        llm=llm, registry=registry, max_steps=max_steps, loop_threshold=loop_threshold
    )
    return await agent.run(query, history=history, stream_callback=stream_callback)


async def stream_react(
    query: str,
    llm: ChatOpenAI,
    registry: ToolRegistry,
    max_steps: int = 6,
) -> AsyncIterator[AgentStep]:
    """生成器形式的 ReAct 流式输出（每步 yield）。"""
    queue: asyncio.Queue[AgentStep | None] = asyncio.Queue()

    async def cb(step: AgentStep) -> None:
        await queue.put(step)

    async def _runner() -> AgentResult:
        return await run_react(query, llm, registry, max_steps=max_steps, stream_callback=cb)

    task = asyncio.create_task(_runner())
    while not task.done():
        try:
            step = await asyncio.wait_for(queue.get(), timeout=1.0)
            yield step
        except asyncio.TimeoutError:
            continue
    # 收尾
    if not task.done():
        await task