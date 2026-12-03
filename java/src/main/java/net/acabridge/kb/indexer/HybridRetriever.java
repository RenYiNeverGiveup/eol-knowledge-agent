package net.acabridge.kb.indexer;

import java.util.List;
import java.util.Map;

/**
 * 混合检索器抽象：BM25 + 向量 + Reranker 三阶段
 *
 * <p>Python 对照（{@code core/hybrid_retriever.py}）：两边接口同构。
 */
public interface HybridRetriever {

    /**
     * 三阶段召回
     *
     * @param query 查询
     * @param topK 返回数量
     * @return 召回文档列表，每项含 docId / title / content / score / permission
     */
    List<Map<String, Object>> retrieve(String query, int topK);
}