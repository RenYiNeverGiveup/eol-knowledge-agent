"""e2e 测试：审计服务 build_from_state。"""
from __future__ import annotations

import json

from eol_kb.audit.audit_service import AuditService, AuditLog


def test_build_from_state_basic():
    """基础字段构造。"""
    state = {
        "userId": 12345,
        "userName": "李四",
        "query": "年假有几天？",
        "intent": "hr",
        "avgRelevanceScore": 0.85,
        "citedDocIds": [1001, 1002],
        "answer": "标准年假为 5 天",
        "needsHumanReview": False,
        "rewriteCount": 0,
    }

    log = AuditService.build_from_state(state, duration_ms=1234, source="web")

    assert isinstance(log, AuditLog)
    assert log.user_id == 12345
    assert log.user_name == "李四"
    assert log.intent == "hr"
    assert log.relevance_score == 0.85
    assert log.duration_ms == 1234
    assert log.cited_doc_ids is not None
    assert "[1001, 1002]" in log.cited_doc_ids
    assert log.source == "web"
    assert log.human_review is False


def test_build_from_state_with_human_review():
    """人工审批场景字段。"""
    state = {
        "userId": 999,
        "query": "test",
        "answer": "test answer",
        "needsHumanReview": True,
        "humanReviewResult": "approved",
        "humanReviewApprover": "审批员A",
    }
    log = AuditService.build_from_state(state, duration_ms=5000)

    assert log.human_review is True
    assert log.human_review_result == "approved"
    assert log.human_review_approver == "审批员A"


def test_build_from_state_handles_missing_fields():
    """缺字段时不报错。"""
    state = {"query": "minimal"}
    log = AuditService.build_from_state(state, duration_ms=100)

    assert log.user_id == 0
    assert log.intent is None
    assert log.cited_doc_ids == "[]"
    assert log.duration_ms == 100
