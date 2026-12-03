"""HumanReview 节点 · 人工确认（Python 端，与 Java 端 HumanReviewNode.java 同构）。

实现：调 HumanReviewService 阻塞等待 Redis Pub/Sub 决策。
"""
from __future__ import annotations

import logging
from typing import Any

from eol_kb.graph.state import KnowledgeState
from eol_kb.review.human_review_service import Decision, HumanReviewService, ReviewRequest

logger = logging.getLogger(__name__)


class HumanReviewNode:
    """人工确认节点（中等相关性问题 0.3 ≤ score < 0.7 触发）。"""

    def __init__(self, review_service: HumanReviewService | None = None):
        self.review_service = review_service

    async def __call__(self, state: KnowledgeState) -> dict[str, Any]:
        user_id = state.get("user_id", 0)
        query = state.get("query", "")
        graded_docs = state.get("graded_docs", []) or []
        score = state.get("avg_relevance_score")

        if not self.review_service:
            # 无审批服务时降级：自动放行
            logger.warning("[HumanReviewNode] 无 review_service，自动放行 user_id=%s", user_id)
            return {
                "needs_human_review": True,
                "human_review_result": "auto_approved_no_service",
                "human_review_approved": True,
            }

        req = ReviewRequest(
            user_id=user_id,
            query=query,
            candidates=graded_docs,
            score=score,
        )
        decision: Decision = await self.review_service.wait_for_decision(req)

        logger.info(
            "[HumanReviewNode] user_id=%s decision=%s approver=%s",
            user_id,
            decision.decision,
            decision.approver,
        )

        return {
            "needs_human_review": True,
            "human_review_result": decision.decision,
            "human_review_approved": decision.decision == "approved",
            "human_review_approver": decision.approver,
            "human_review_comment": decision.comment,
            "human_review_source": decision.source,
        }
