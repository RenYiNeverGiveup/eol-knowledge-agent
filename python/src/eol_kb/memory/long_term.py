"""长期记忆：跨会话的用户偏好 + 事实（Redis HASH）。

★ 存储结构：
- 用户偏好: kb:user:{uid}:prefs   （HASH，key=字段, value=值）
- 用户事实: kb:user:{uid}:facts   （LIST，每条 JSON 字符串）
- TTL:      90 天（Settings.long_term_ttl_days）

★ 用法：
- Agent 完成一轮后，LLM 抽取用户偏好/事实 → save_pref / save_fact
- 下次会话开始时，load_all() 把长期记忆注入 Prompt

Java 对照：net.acabridge.kb.memory.LongTermMemory。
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


class LongTermMemory:
    """用户级长期记忆。"""

    PREF_PREFIX = "kb:user:"
    PREF_SUFFIX = ":prefs"
    FACT_SUFFIX = ":facts"

    def __init__(self, redis_url: str, ttl_days: int = 90):
        self._redis_url = redis_url
        self._ttl_seconds = ttl_days * 86400
        self._redis: Any = None

    async def _ensure_redis(self) -> Any:
        if aioredis is None:
            raise RuntimeError("redis 包未安装")
        if self._redis is None:
            self._redis = aioredis.from_url(self._redis_url, decode_responses=True)
        return self._redis

    def _pref_key(self, user_id: int) -> str:
        return f"{self.PREF_PREFIX}{user_id}{self.PREF_SUFFIX}"

    def _fact_key(self, user_id: int) -> str:
        return f"{self.PREF_PREFIX}{user_id}{self.FACT_SUFFIX}"

    # ===== 偏好（结构化 KV）=====
    async def save_pref(self, user_id: int, key: str, value: Any) -> None:
        """保存用户偏好（如 "language=zh", "department=hr"）。"""
        r = await self._ensure_redis()
        await r.hset(self._pref_key(user_id), key, json.dumps(value, ensure_ascii=False))
        await r.expire(self._pref_key(user_id), self._ttl_seconds)

    async def get_pref(self, user_id: int, key: str) -> Any | None:
        """读取单个偏好。"""
        r = await self._ensure_redis()
        raw = await r.hget(self._pref_key(user_id), key)
        return json.loads(raw) if raw else None

    async def get_all_prefs(self, user_id: int) -> dict[str, Any]:
        """读取用户全部偏好。"""
        r = await self._ensure_redis()
        raw = await r.hgetall(self._pref_key(user_id))
        return {k: json.loads(v) for k, v in raw.items()}

    # ===== 事实（自由文本）=====
    async def save_fact(self, user_id: int, fact: str, source: str = "") -> None:
        """保存一条用户事实（如"用户在 HR 部门工作 5 年"）。"""
        r = await self._ensure_redis()
        item = {"fact": fact, "source": source, "ts": int(time.time() * 1000)}
        await r.rpush(self._fact_key(user_id), json.dumps(item, ensure_ascii=False))
        await r.expire(self._fact_key(user_id), self._ttl_seconds)

    async def list_facts(self, user_id: int, limit: int = 20) -> list[dict[str, Any]]:
        """列出最近 N 条事实。"""
        r = await self._ensure_redis()
        raw = await r.lrange(self._fact_key(user_id), -limit, -1)
        return [json.loads(x) for x in raw]

    async def load_all(self, user_id: int) -> dict[str, Any]:
        """一键加载全部长期记忆（注入 Prompt 用）。"""
        return {
            "prefs": await self.get_all_prefs(user_id),
            "facts": await self.list_facts(user_id),
        }

    async def close(self) -> None:
        if self._redis is not None:
            await self._redis.aclose()
            self._redis = None