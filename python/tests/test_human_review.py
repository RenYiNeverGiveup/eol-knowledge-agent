"""e2e 测试：人工审批 Redis Pub/Sub 流程（mock Redis）。"""
from __future__ import annotations

import asyncio

import pytest

from eol_kb.review.human_review_service import HumanReviewService, ReviewRequest
from tests import MockRedis


@pytest.mark.asyncio
async def test_wait_for_decision_approved(monkeypatch):
    """审批人提交 approved → 返回 approved。"""
    redis = MockRedis()
    service = HumanReviewService(timeout_seconds=2)
    service._redis = redis  # 直接注入 mock

    req = ReviewRequest(user_id=1, query="test", candidates=[], score=0.5)

    # 启动等待任务
    task = asyncio.create_task(service.wait_for_decision(req))
    await asyncio.sleep(0.1)

    # 找到 review_id（从 pending cache 读取）
    keys = await redis.keys("kb:review:pending:*")
    assert len(keys) == 1
    review_id = keys[0].split(":")[-1]

    await service.submit_decision(review_id, "approved", "测试审批人", "OK")
    decision = await asyncio.wait_for(task, timeout=2)

    assert decision.decision == "approved"
    assert decision.approver == "测试审批人"
    assert decision.source == "received"


@pytest.mark.asyncio
async def test_wait_for_decision_timeout(monkeypatch):
    """无审批人响应 → 超时自动放行。"""
    redis = MockRedis()
    service = HumanReviewService(timeout_seconds=1)
    service._redis = redis

    req = ReviewRequest(user_id=2, query="timeout_test", candidates=[])
    decision = await service.wait_for_decision(req)

    assert decision.decision == "timeout"
    assert decision.source == "auto_approved_on_timeout"


@pytest.mark.asyncio
async def test_submit_decision_publishes_to_channel():
    """submit_decision 应发布到对应 review_id 的 channel。"""
    redis = MockRedis()
    service = HumanReviewService()
    service._redis = redis

    # 预订阅
    pubsub = redis.subscribe("kb:review:decision:test123")

    await service.submit_decision("test123", "rejected", "审批员", "不通过")

    # 等待并取一条
    msg = await asyncio.wait_for(pubsub.queue.get(), timeout=2)
    import json

    payload = json.loads(msg)
    assert payload["decision"] == "rejected"
    assert payload["approver"] == "审批员"

    await pubsub.aclose()


@pytest.mark.asyncio
async def test_list_pending_returns_stored_items():
    """list_pending 应返回所有 pending 项。"""
    redis = MockRedis()
    service = HumanReviewService()
    service._redis = redis

    await redis.set(
        "kb:review:pending:aaa",
        '{"reviewId": "aaa", "query": "test1"}',
        ex=60,
    )
    await redis.set(
        "kb:review:pending:bbb",
        '{"reviewId": "bbb", "query": "test2"}',
        ex=60,
    )

    items = await service.list_pending()
    assert len(items) == 2
    queries = {i["query"] for i in items}
    assert queries == {"test1", "test2"}
