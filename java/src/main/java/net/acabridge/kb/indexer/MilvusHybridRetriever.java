package net.acabridge.kb.indexer;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import net.acabridge.kb.embedding.EmbeddingService;
import org.springframework.stereotype.Component;

import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * ★ Milvus 三阶段混合检索器（生产级完整实现）
 *
 * <p>流水线：
 * <ol>
 *   <li><b>BM25 关键词召回</b>（ES 倒排索引，Top-K×2）</li>
 *   <li><b>向量召回</b>（Milvus HNSW 索引，Top-K×2）</li>
 *   <li><b>RRF 融合去重</b>（Reciprocal Rank Fusion）</li>
 *   <li><b>BGE-reranker 重排</b>（Top-K 精排）</li>
 * </ol>
 *
 * <p>Python 对照：python/src/eol_kb/indexer/milvus_hybrid_retriever.py
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class MilvusHybridRetriever implements HybridRetriever {

    private final EsBm25Retriever bm25Retriever;
    private final MilvusVectorStore milvusStore;
    private final BgeReranker bgeReranker;
    private final EmbeddingService embeddingService;

    private static final int RRF_K = 60;
    private static final double BM25_WEIGHT = 0.4;
    private static final double VECTOR_WEIGHT = 0.6;

    @Override
    public List<Map<String, Object>> retrieve(String query, int topK) {
        long start = System.currentTimeMillis();

        // Stage 1: BM25 关键词召回
        List<Map<String, Object>> bm25Hits = bm25Retriever.search(query, topK * 2);
        log.debug("[HybridRetriever] BM25 召回 {} 篇", bm25Hits.size());

        // Stage 2: 向量召回
        List<Float> queryEmbedding = embeddingService.embed(query);
        List<Map<String, Object>> vectorHits = milvusStore.search(queryEmbedding, topK * 2);
        log.debug("[HybridRetriever] 向量召回 {} 篇", vectorHits.size());

        // Stage 3: RRF 融合
        List<Map<String, Object>> fused = rrfFusion(bm25Hits, vectorHits);
        log.debug("[HybridRetriever] RRF 融合后 {} 篇", fused.size());

        // Stage 4: BGE-reranker 重排
        List<Map<String, Object>> reranked = bgeReranker.rerank(query, fused, topK);
        log.debug("[HybridRetriever] 重排后 {} 篇，耗时 {} ms", reranked.size(), System.currentTimeMillis() - start);

        return reranked;
    }

    /**
     * RRF (Reciprocal Rank Fusion) 融合去重
     *
     * <p>公式：<code>score = Σ weight / (k + rank_i)</code>，k 通常取 60。
     * <p>BM25 和向量各自有排名，融合后按融合分排序。
     */
    private List<Map<String, Object>> rrfFusion(
            List<Map<String, Object>> bm25Hits,
            List<Map<String, Object>> vectorHits) {

        Map<Long, Map<String, Object>> fusedMap = new LinkedHashMap<>();
        Map<Long, Double> fusedScores = new HashMap<>();

        // BM25 排名贡献
        for (int i = 0; i < bm25Hits.size(); i++) {
            Map<String, Object> doc = bm25Hits.get(i);
            Long docId = ((Number) doc.get("docId")).longValue();
            fusedMap.putIfAbsent(docId, doc);
            fusedScores.merge(docId, BM25_WEIGHT / (RRF_K + (i + 1)), Double::sum);
        }

        // 向量排名贡献
        for (int i = 0; i < vectorHits.size(); i++) {
            Map<String, Object> doc = vectorHits.get(i);
            Long docId = ((Number) doc.get("docId")).longValue();
            // 用向量召回补全 content（BM25 召回可能没有完整 content）
            if (!fusedMap.containsKey(docId) || fusedMap.get(docId).get("content") == null) {
                fusedMap.put(docId, doc);
            }
            fusedScores.merge(docId, VECTOR_WEIGHT / (RRF_K + (i + 1)), Double::sum);
        }

        // 排序
        List<Map.Entry<Long, Double>> sorted = new java.util.ArrayList<>(fusedScores.entrySet());
        sorted.sort((a, b) -> Double.compare(b.getValue(), a.getValue()));

        List<Map<String, Object>> result = new java.util.ArrayList<>();
        for (Map.Entry<Long, Double> entry : sorted) {
            Map<String, Object> doc = fusedMap.get(entry.getKey());
            doc.put("rrfScore", entry.getValue());
            result.add(doc);
        }
        return result;
    }
}