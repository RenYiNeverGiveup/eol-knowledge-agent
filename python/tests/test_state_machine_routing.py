"""e2e 测试：LangGraph 状态机路由决策。

验证 _route_after_grader 与 _route_after_human_review 决策正确。
"""
from __future__ import annotations

from eol_kb.graph.knowledge_graph import (
    NODE_HUMAN_REVIEW,
    NODE_REWRITE,
    NODE_WRITER,
    _route_after_grader,
    _route_after_human_review,
)


def test_route_after_grader_low_score():
    """score < 0.3 → Rewrite"""
    state = {"avg_relevance_score": 0.1}
    assert _route_after_grader(state) == NODE_REWRITE


def test_route_after_grader_medium_score():
    """0.3 ≤ score < 0.7 → HumanReview"""
    state = {"avg_relevance_score": 0.5}
    assert _route_after_grader(state) == NODE_HUMAN_REVIEW


def test_route_after_grader_high_score():
    """score ≥ 0.7 → Writer"""
    state = {"avg_relevance_score": 0.85}
    assert _route_after_grader(state) == NODE_WRITER


def test_route_after_grader_boundary():
    """边界值：0.3 / 0.7"""
    assert _route_after_grader({"avg_relevance_score": 0.3}) == NODE_HUMAN_REVIEW
    assert _route_after_grader({"avg_relevance_score": 0.7}) == NODE_WRITER
    assert _route_after_grader({"avg_relevance_score": 0.299}) == NODE_REWRITE


def test_route_after_human_review_approved():
    """审批通过 → Writer"""
    state = {"human_review_approved": True}
    assert _route_after_human_review(state) == NODE_WRITER


def test_route_after_human_review_rejected_within_limit():
    """拒绝但未超限 → Rewrite"""
    state = {"human_review_approved": False, "rewrite_count": 1, "max_rewrite": 3}
    assert _route_after_human_review(state) == NODE_REWRITE


def test_route_after_human_review_rejected_exceeds_limit():
    """拒绝且超限 → 降级 Writer"""
    state = {"human_review_approved": False, "rewrite_count": 3, "max_rewrite": 3}
    assert _route_after_human_review(state) == NODE_WRITER
