"""HumanReview 服务（Python 端，与 Java 端 HumanReviewService.java 同构）。

实现：
- notify_review：写 Redis 缓存 + Pub channel kb:review:notify
- submit_decision：Pub channel kb:review:decision:{review_id}
- wait_for_decision：阻塞订阅 decision channel，带超时
"""
from __future__ import annotations

import asyncio
import json
import logging
import uuid
from dataclasses import dataclass
from typing import Any

import redis.asyncio as aioredis

logger = logging.getLogger(__name__)


@dataclass
class ReviewRequest:
    user_id: int
    query: str
    candidates: list[dict[str, Any]]
    score: float | None = None


@dataclass
class Decision:
    decision: str  # approved / rejected / timeout
    approver: str | None
    comment: str | None
    source: str


class HumanReviewService:
    """HumanReview 服务（Redis Pub/Sub 实现）。"""

    NOTIFY_CHANNEL = "kb:review:notify"
    DECISION_CHANNEL_PREFIX = "kb:review:decision:"
    PENDING_KEY_PREFIX = "kb:review:pending:"
    PENDING_TTL = 2 * 3600  # 2 小时

    def __init__(
        self,
        redis_url: str = "redis://127.0.0.1:6379/0",
        timeout_seconds: int = 300,
        approval_chat_id: str = "",
    ):
        self.redis_url = redis_url
        self.timeout_seconds = timeout_seconds
        self.approval_chat_id = approval_chat_id
        self._redis: aioredis.Redis | None = None

    async def _ensure_redis(self) -> aioredis.Redis:
        if not self._redis:
            self._redis = aioredis.from_url(self.redis_url, decode_responses=True)
        return self._redis

    async def wait_for_decision(self, req: ReviewRequest) -> Decision:
        """阻塞等待审批结果。"""
        review_id = uuid.uuid4().hex[:16]
        r = await self._ensure_redis()

        # 1. 写 pending 缓存
        pending = {
            "reviewId": review_id,
            "userId": req.user_id,
            "query": req.query,
            "candidates": req.candidates,
            "score": req.score,
        }
        await r.set(
            self.PENDING_KEY_PREFIX + review_id,
            json.dumps(pending, ensure_ascii=False),
            ex=self.PENDING_TTL,
        )

        # 2. Pub 通知到审批群
        await r.publish(
            self.NOTIFY_CHANNEL,
            json.dumps(
                {
                    **pending,
                    "approvalChatId": self.approval_chat_id,
                    "pendingKey": self.PENDING_KEY_PREFIX + review_id,
                },
                ensure_ascii=False,
            ),
        )
        logger.info(
            "[HumanReviewService] 发起审批 review_id=%s user_id=%s query='%s'",
            review_id,
            req.user_id,
            req.query,
        )

        # 3. 阻塞订阅 decision channel
        channel = self.DECISION_CHANNEL_PREFIX + review_id
        pubsub = r.pubsub()
        await pubsub.subscribe(channel)
        try:
            async def _wait():
                async for msg in pubsub.listen():
                    if msg.get("type") != "message":
                        continue
                    try:
                        return json.loads(msg["data"])
                    except Exception as e:
                        logger.error("[HumanReviewService] 解析决策失败: %s", e)
                return None

            payload = await asyncio.wait_for(_wait(), timeout=self.timeout_seconds)
            if payload is None:
                return Decision("timeout", None, "审批超时自动放行", "auto_approved_on_timeout")

            logger.info(
                "[HumanReviewService] 收到决策 review_id=%s decision=%s approver=%s",
                review_id,
                payload.get("decision"),
                payload.get("approver"),
            )
            return Decision(
                decision=payload.get("decision", "approved"),
                approver=payload.get("approver"),
                comment=payload.get("comment"),
                source="received",
            )
        except asyncio.TimeoutError:
            logger.warning(
                "[HumanReviewService] 审批超时 review_id=%s timeout=%ds",
                review_id,
                self.timeout_seconds,
            )
            return Decision("timeout", None, "审批超时自动放行", "auto_approved_on_timeout")
        finally:
            await pubsub.unsubscribe(channel)
            await pubsub.aclose()
            await r.delete(self.PENDING_KEY_PREFIX + review_id)

    async def submit_decision(
        self,
        review_id: str,
        decision: str,
        approver: str,
        comment: str = "",
    ) -> None:
        """提交决策（由 FastAPI /kb/review/decide 调用）。"""
        r = await self._ensure_redis()
        payload = {
            "reviewId": review_id,
            "decision": decision,
            "approver": approver,
            "comment": comment,
            "timestamp": int(asyncio.get_event_loop().time() * 1000),
        }
        await r.publish(self.DECISION_CHANNEL_PREFIX + review_id, json.dumps(payload, ensure_ascii=False))
        logger.info(
            "[HumanReviewService] 提交决策 review_id=%s decision=%s approver=%s",
            review_id,
            decision,
            approver,
        )

    async def list_pending(self) -> list[dict[str, Any]]:
        """查询待审批列表。"""
        r = await self._ensure_redis()
        keys = await r.keys(self.PENDING_KEY_PREFIX + "*")
        items: list[dict[str, Any]] = []
        for key in keys:
            value = await r.get(key)
            if value:
                items.append(json.loads(value))
        return items

    async def close(self) -> None:
        if self._redis:
            await self._redis.aclose()
