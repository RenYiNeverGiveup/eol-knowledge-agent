"""Token 窗口管理：tiktoken 计数 + 超限压缩。

★ 思路：
1. count(messages) → tiktoken 计算总 token 数
2. fit(messages) → 超 max_tokens 时调用 compressor 压缩
3. 默认压缩策略：保留系统消息 + 最近 N 轮对话

★ 选择 tiktoken 而非自己估算：
- 主流 LLM 真实用 tiktoken（GPT / Qwen DashScope 都兼容 cl100k_base）
- 精度比 len(text) / 4 高 30%
"""
from __future__ import annotations

import logging
from typing import Any, Protocol

import tiktoken

logger = logging.getLogger(__name__)


class Compressor(Protocol):
    """压缩器协议：传入超出 token 数的消息列表，返回压缩后的列表。"""

    async def compress(self, messages: list[dict[str, Any]], max_tokens: int) -> list[dict[str, Any]]:
        ...


class DefaultCompressor:
    """默认压缩器：保留 system 消息 + 最近 N 轮对话。"""

    def __init__(self, keep_recent_turns: int = 4):
        self._keep_recent = keep_recent_turns

    async def compress(self, messages: list[dict[str, Any]], max_tokens: int) -> list[dict[str, Any]]:
        system_msgs = [m for m in messages if m.get("role") == "system"]
        non_system = [m for m in messages if m.get("role") != "system"]
        recent = non_system[-self._keep_recent * 2 :]  # user + assistant 一对 = 1 turn
        return system_msgs + recent


class TokenWindow:
    """Token 窗口管理器。"""

    def __init__(
        self,
        model: str = "gpt-4",
        max_tokens: int = 4000,
        compressor: Compressor | None = None,
    ):
        self._max = max_tokens
        # 不同模型用不同 encoding；cl100k_base 是 Qwen / GPT-4 通用
        try:
            self._enc = tiktoken.encoding_for_model(model)
        except KeyError:
            self._enc = tiktoken.get_encoding("cl100k_base")
        self._compressor = compressor or DefaultCompressor()

    def count(self, messages: list[dict[str, Any]]) -> int:
        """计算消息列表总 token 数。"""
        total = 0
        for msg in messages:
            content = msg.get("content", "")
            if isinstance(content, list):
                content = json.dumps(content)
            total += len(self._enc.encode(content))
            # role 字段占 ~4 tokens
            total += 4
        return total

    async def fit(self, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """如果超 max_tokens 则压缩，否则原样返回。"""
        cur = self.count(messages)
        if cur <= self._max:
            return messages
        logger.info("[TokenWindow] %d > %d 触发压缩", cur, self._max)
        compressed = await self._compressor.compress(messages, self._max)
        new_count = self.count(compressed)
        logger.info("[TokenWindow] 压缩后 %d tokens (%.0f%%)", new_count, new_count / cur * 100)
        return compressed

    @property
    def max_tokens(self) -> int:
        return self._max


# 避免引入 json 在文件顶部，直接用
import json  # noqa: E402