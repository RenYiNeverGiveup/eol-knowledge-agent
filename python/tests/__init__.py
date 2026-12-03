"""Python 端公共测试工具（mock Redis / ES / Milvus）。"""
from __future__ import annotations

import asyncio
from typing import Any


class MockRedis:
    """最小化 Redis mock（覆盖 Pub/Sub + 缓存）。"""

    def __init__(self):
        self.data: dict[str, str] = {}
        self.channels: dict[str, list[asyncio.Queue]] = {}

    async def get(self, key: str) -> str | None:
        return self.data.get(key)

    async def set(self, key: str, value: str, ex: int | None = None) -> None:
        self.data[key] = value

    async def delete(self, key: str) -> None:
        self.data.pop(key, None)

    async def keys(self, pattern: str) -> list[str]:
        import fnmatch

        return [k for k in self.data.keys() if fnmatch.fnmatch(k, pattern)]

    async def publish(self, channel: str, message: str) -> int:
        for q in self.channels.get(channel, []):
            await q.put(message)
        return len(self.channels.get(channel, []))

    def subscribe(self, channel: str):
        q: asyncio.Queue = asyncio.Queue()
        self.channels.setdefault(channel, []).append(q)
        return _MockPubSub(self, channel, q)

    def pubsub(self):
        """返回默认 pubsub（订阅时再指定 channel）。"""
        return _MockPubSubManager(self)

    async def aclose(self) -> None:
        pass


class _MockPubSubManager:
    def __init__(self, redis: MockRedis):
        self.redis = redis
        self.queue: asyncio.Queue | None = None
        self.channel: str | None = None

    async def subscribe(self, channel: str) -> None:
        self.channel = channel
        self.queue = asyncio.Queue()
        self.redis.channels.setdefault(channel, []).append(self.queue)

    async def unsubscribe(self, channel: str) -> None:
        if self.queue and channel in self.redis.channels:
            try:
                self.redis.channels[channel].remove(self.queue)
            except ValueError:
                pass

    async def listen(self):
        if not self.queue:
            return
        while True:
            msg = await self.queue.get()
            yield {"type": "message", "data": msg, "channel": self.channel}

    async def aclose(self) -> None:
        pass


class _MockPubSub:
    def __init__(self, redis: MockRedis, channel: str, queue: asyncio.Queue):
        self.redis = redis
        self.channel = channel
        self.queue = queue

    async def subscribe(self, channel: str) -> None:
        self.channel = channel

    async def unsubscribe(self, channel: str) -> None:
        if channel in self.redis.channels:
            try:
                self.redis.channels[channel].remove(self.queue)
            except ValueError:
                pass

    async def listen(self):
        while True:
            msg = await self.queue.get()
            yield {"type": "message", "data": msg, "channel": self.channel}

    async def aclose(self) -> None:
        pass
