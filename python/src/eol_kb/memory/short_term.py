"""短期记忆：会话级对话历史（Redis LIST）。

★ 存储结构：
- key:    kb:session:{session_id}:msgs  （LIST）
- value:  JSON 序列化的 {role, content, ts, meta}
- 容量:   max_messages（默认 10 轮 = 20 条）

★ 特性：
- LRANGE 获取最近 N 条（O(N) 但 N 小）
- LTRIM 截断超出容量的旧消息
- TTL 自动过期（默认 24h）

Java 对照：net.acabridge.kb.memory.ShortTermMemory（用 Spring Data Redis）。
"""
from __future__ import annotations

import json
import logging
import time
from typing import Any

try:
    import redis.asyncio as aioredis
except ImportError:
    aioredis = None  # type: ignore

logger = logging.getLogger(__name__)


class ShortTermMemory:
    """会话级短期记忆。"""

    KEY_PREFIX = "kb:session:"
    KEY_SUFFIX = ":msgs"

    def __init__(self, redis_url: str, max_messages: int = 20, ttl_seconds: int = 86400):
        self._redis_url = redis_url
        self._max = max_messages
        self._ttl = ttl_seconds
        self._redis: Any = None

    async def _ensure_redis(self) -> Any:
        if aioredis is None:
            raise RuntimeError("redis 包未安装")
        if self._redis is None:
            self._redis = aioredis.from_url(self._redis_url, decode_responses=True)
        return self._redis

    def _key(self, session_id: str) -> str:
        return f"{self.KEY_PREFIX}{session_id}{self.KEY_SUFFIX}"

    async def append(self, session_id: str, message: dict[str, Any]) -> None:
        """追加一条消息，自动截断超出容量的旧消息。"""
        message.setdefault("ts", int(time.time() * 1000))
        r = await self._ensure_redis()
        key = self._key(session_id)
        await r.rpush(key, json.dumps(message, ensure_ascii=False))
        # 保留最新 max_messages 条
        await r.ltrim(key, -self._max, -1)
        # 设置 TTL
        await r.expire(key, self._ttl)

    async def get_recent(self, session_id: str, limit: int | None = None) -> list[dict[str, Any]]:
        """获取最近 N 条消息（默认全部保留的）。"""
        r = await self._ensure_redis()
        key = self._key(session_id)
        n = limit or self._max
        raw = await r.lrange(key, -n, -1)
        return [json.loads(m) for m in raw]

    async def clear(self, session_id: str) -> None:
        """清空会话。"""
        r = await self._ensure_redis()
        await r.delete(self._key(session_id))

    async def size(self, session_id: str) -> int:
        """获取会话消息条数。"""
        r = await self._ensure_redis()
        return int(await r.llen(self._key(session_id)))

    async def close(self) -> None:
        if self._redis is not None:
            await self._redis.aclose()
            self._redis = None