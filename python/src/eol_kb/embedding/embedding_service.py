"""Embedding 服务（Python 端，与 Java 端 EmbeddingService.java 同构）。

模型：Qwen text-embedding-v3，1024 维
缓存：Redis MD5 key，TTL 30 天
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
from typing import Any

import httpx
import redis.asyncio as aioredis

logger = logging.getLogger(__name__)


class EmbeddingService:
    """Embedding 服务 + Redis 异步缓存。"""

    CACHE_KEY_PREFIX = "kb:embedding:"
    CACHE_TTL = 30 * 24 * 3600  # 30 天
    DEFAULT_MODEL = "text-embedding-v3"
    DEFAULT_DIM = 1024

    def __init__(
        self,
        api_key: str,
        base_url: str = "https://dashscope.aliyuncs.com/api/v1",
        model: str = DEFAULT_MODEL,
        redis_url: str = "redis://127.0.0.1:6379/0",
        cache_enabled: bool = True,
    ):
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.cache_enabled = cache_enabled
        self._client = httpx.AsyncClient(timeout=30.0)
        self._redis: aioredis.Redis | None = None
        if cache_enabled:
            try:
                self._redis = aioredis.from_url(redis_url, decode_responses=True)
            except Exception as e:
                logger.warning("[EmbeddingService] Redis 连接失败，禁用缓存: %s", e)
                self.cache_enabled = False

    async def embed(self, text: str) -> list[float]:
        """计算单个文本的 Embedding（带缓存）。"""
        if not text or not text.strip():
            return []

        # 查缓存
        if self.cache_enabled:
            cached = await self._get_cache(text)
            if cached is not None:
                return cached

        # 调 DashScope
        embedding = await self._call_api(text)

        # 写缓存
        if self.cache_enabled and embedding:
            await self._set_cache(text, embedding)

        return embedding

    async def embed_batch(self, texts: list[str]) -> list[list[float]]:
        """批量 Embedding。"""
        return await asyncio.gather(*[self.embed(t) for t in texts])

    async def _call_api(self, text: str) -> list[float]:
        """调 DashScope Embedding API。"""
        url = f"{self.base_url}/services/embeddings/text-embedding/text-embedding"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        payload = {
            "model": self.model,
            "input": {"texts": [text]},
            "parameters": {"text_type": "query"},
        }
        try:
            resp = await self._client.post(url, json=payload, headers=headers)
            resp.raise_for_status()
            data = resp.json()
            emb = data["output"]["embeddings"][0]["embedding"]
            return [float(x) for x in emb]
        except Exception as e:
            logger.error("[EmbeddingService] API 调用失败: %s", e)
            return []

    def _md5(self, text: str) -> str:
        return hashlib.md5(text.encode("utf-8")).hexdigest()

    async def _get_cache(self, text: str) -> list[float] | None:
        if not self._redis:
            return None
        try:
            cached = await self._redis.get(self.CACHE_KEY_PREFIX + self._md5(text))
            if cached:
                return [float(x) for x in json.loads(cached)]
        except Exception as e:
            logger.warning("[EmbeddingService] 缓存读取失败: %s", e)
        return None

    async def _set_cache(self, text: str, embedding: list[float]) -> None:
        if not self._redis:
            return
        try:
            await self._redis.set(
                self.CACHE_KEY_PREFIX + self._md5(text),
                json.dumps(embedding),
                ex=self.CACHE_TTL,
            )
        except Exception as e:
            logger.warning("[EmbeddingService] 缓存写入失败: %s", e)

    async def invalidate(self, text: str) -> None:
        """失效缓存（文档更新时调用）。"""
        if self._redis:
            try:
                await self._redis.delete(self.CACHE_KEY_PREFIX + self._md5(text))
            except Exception:
                pass

    async def close(self) -> None:
        await self._client.aclose()
        if self._redis:
            await self._redis.aclose()
