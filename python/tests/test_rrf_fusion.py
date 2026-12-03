"""e2e 测试：BM25 + 向量 RRF 融合（无外部依赖）。

★ v5 迁移：MilvusHybridRetriever → EsHybridRetriever（融合算法保持完全一致）
"""
from __future__ import annotations

from eol_kb.indexer.es_hybrid_retriever import EsHybridRetriever


def _make_retriever_with_weights(bm25_w=0.4, vec_w=0.6):
    """构造一个带权重的 retriever（绕过 __init__ 避免外部依赖）。"""
    r = EsHybridRetriever.__new__(EsHybridRetriever)
    r.bm25_weight = bm25_w
    r.vector_weight = vec_w
    return r


def test_rrf_fusion_merges_bm25_and_vector():
    """BM25 和向量结果应被 RRF 融合去重。"""
    bm25_hits = [
        {"docId": 1, "content": "A"},
        {"docId": 2, "content": "B"},
        {"docId": 3, "content": "C"},
    ]
    vector_hits = [
        {"docId": 2, "content": "B"},  # 与 bm25 重叠
        {"docId": 4, "content": "D"},
        {"docId": 1, "content": "A"},  # 与 bm25 重叠
    ]

    retriever = _make_retriever_with_weights()
    fused = retriever._rrf_fusion(bm25_hits, vector_hits)

    # 验证：去重后只剩 4 个 docId
    doc_ids = [d["docId"] for d in fused]
    assert sorted(doc_ids) == [1, 2, 3, 4], f"期望 [1,2,3,4]，实际 {doc_ids}"

    # 验证：docId 1 和 2 在两个列表都出现，RRF 分应更高
    scores = {d["docId"]: d["rrfScore"] for d in fused}
    assert scores[1] > scores[3], "docId=1（双源）应高于 docId=3（仅 BM25）"
    assert scores[2] > scores[4], "docId=2（双源）应高于 docId=4（仅向量）"

    # 验证：RRF 分按降序排
    sorted_scores = [d["rrfScore"] for d in fused]
    assert sorted_scores == sorted(sorted_scores, reverse=True)


def test_rrf_fusion_handles_empty():
    """空输入应返回空列表。"""
    retriever = _make_retriever_with_weights()
    assert retriever._rrf_fusion([], []) == []
    result = retriever._rrf_fusion([{"docId": 1, "content": "x"}], [])
    assert len(result) == 1
    assert result[0]["docId"] == 1
    expected = retriever.BM25_WEIGHT / (retriever.RRF_K + 1)
    assert abs(result[0]["rrfScore"] - expected) < 1e-9


def test_rrf_fusion_completes_content():
    """BM25 缺 content 时，向量召回补全。"""
    bm25_hits = [{"docId": 1, "content": None}]  # BM25 缺 content
    vector_hits = [{"docId": 1, "content": "from_vector"}]

    retriever = _make_retriever_with_weights()
    fused = retriever._rrf_fusion(bm25_hits, vector_hits)
    assert len(fused) == 1
    assert fused[0]["content"] == "from_vector"
