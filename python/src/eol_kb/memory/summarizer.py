"""滑动窗口摘要器：长对话自动摘要压缩。

★ 场景：对话超过 N 轮时，把最早 K 轮对话压缩成一条 system summary。
★ 实现：调 LLM（Qwen / GPT）生成摘要，作为新的 system 消息插入。

★ 与 TokenWindow.compress 区别：
- TokenWindow 粗暴丢消息
- SlidingWindowSummarizer 智能摘要（保留语义）

Java 对照：net.acabridge.kb.memory.SlidingWindowSummarizer。
"""
from __future__ import annotations

import logging
from typing import Any

from langchain_core.messages import HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI

logger = logging.getLogger(__name__)


SUMMARIZE_PROMPT = """你是一个对话摘要助手。请把以下对话历史压缩成简洁摘要（200 字内），保留：
1. 用户核心诉求
2. 已达成的事实结论
3. 待解决的开放问题

对话历史：
{history}

摘要："""


class SlidingWindowSummarizer:
    """滑动窗口摘要器：把 N 轮对话压缩为 1 条 system message。"""

    def __init__(self, llm: ChatOpenAI, max_messages_before_summary: int = 12):
        self._llm = llm
        self._threshold = max_messages_before_summary

    async def maybe_summarize(
        self, messages: list[dict[str, Any]]
    ) -> tuple[list[dict[str, Any]], bool]:
        """如果消息数超过阈值则触发摘要。

        Returns:
            (处理后的消息列表, 是否触发了摘要)
        """
        if len(messages) < self._threshold:
            return messages, False

        # 把最早的 (len - threshold/2) 轮摘要
        keep_tail = self._threshold // 2
        to_summarize = messages[:-keep_tail] if keep_tail > 0 else messages
        to_keep = messages[-keep_tail:] if keep_tail > 0 else []

        if not to_summarize:
            return messages, False

        history_text = "\n".join(
            f"[{m.get('role', '?')}] {m.get('content', '')}" for m in to_summarize
        )

        try:
            resp = await self._llm.ainvoke(
                [
                    SystemMessage(content="你是摘要助手。"),
                    HumanMessage(content=SUMMARIZE_PROMPT.format(history=history_text)),
                ]
            )
            summary_text = resp.content
        except Exception as e:
            logger.exception("[Summarizer] 摘要失败，跳过: %s", e)
            return messages, False

        summary_msg = {
            "role": "system",
            "content": f"[对话历史摘要]\n{summary_text}",
            "meta": {"type": "summary", "summarized_count": len(to_summarize)},
        }
        new_messages = [summary_msg] + to_keep
        logger.info(
            "[Summarizer] 摘要了 %d 条 → 1 条 summary，保留 %d 条",
            len(to_summarize),
            len(to_keep),
        )
        return new_messages, True