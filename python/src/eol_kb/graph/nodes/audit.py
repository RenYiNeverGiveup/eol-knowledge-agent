"""Audit 节点 · 审计日志（Python 端，与 Java 端 AuditNode.java 同构）。"""
from __future__ import annotations

import logging
import time
from typing import Any

from eol_kb.audit.audit_service import AuditService
from eol_kb.graph.state import KnowledgeState

logger = logging.getLogger(__name__)


class AuditNode:
    """审计日志节点。"""

    def __init__(self, audit_service: AuditService | None = None):
        self.audit_service = audit_service

    async def __call__(self, state: KnowledgeState) -> dict[str, Any]:
        start = state.get("start_time") or time.time()
        duration_ms = int((time.time() - start) * 1000)

        state_dict = {
            "userId": state.get("user_id"),
            "userName": state.get("user_name"),
            "query": state.get("query", ""),
            "intent": state.get("intent"),
            "avgRelevanceScore": state.get("avg_relevance_score"),
            "citedDocIds": state.get("cited_doc_ids", []),
            "answer": state.get("answer", ""),
            "needsHumanReview": state.get("needs_human_review", False),
            "humanReviewResult": state.get("human_review_result"),
            "humanReviewApprover": state.get("human_review_approver"),
            "rewriteCount": state.get("rewrite_count", 0),
            "permissionDocCount": state.get("permission_doc_count"),
            "errorMsg": state.get("error_msg"),
        }

        if self.audit_service:
            log = AuditService.build_from_state(state_dict, duration_ms, "kb_agent")
            # fire-and-forget
            import asyncio

            asyncio.create_task(self.audit_service.record_async(log))
            audit_id = log.id
        else:
            audit_id = None

        logger.info(
            "[AuditNode] user_id=%s intent=%s duration_ms=%d audit_id=%s",
            state_dict["userId"],
            state_dict["intent"],
            duration_ms,
            audit_id,
        )

        return {
            "audit_id": audit_id,
            "audit_log": [state_dict],
            "duration_ms": duration_ms,
        }
