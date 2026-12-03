package net.acabridge.kb.graph.nodes;

import com.alibaba.cloud.ai.graph.action.AsyncNodeAction;
import com.alibaba.cloud.ai.graph.OverAllState;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import net.acabridge.kb.indexer.HybridRetriever;

import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;

/**
 * Retriever 节点 · RAG 三阶段召回
 *
 * <p>职责：BM25 + 向量 + Reranker 三阶段召回 Top-K 文档。
 *
 * <p>Python 对照（{@code graph/nodes/retriever.py}）：使用 langchain 的 EnsembleRetriever + BGE-reranker。
 */
@Slf4j
@RequiredArgsConstructor
public class RetrieverNode implements AsyncNodeAction {

    private final HybridRetriever hybridRetriever;

    private static final int TOP_K = 20;

    @Override
    public CompletableFuture<Map<String, Object>> apply(OverAllState state) {
        String query = (String) state.value("rewrittenQuery").orElse("");
        if (query == null || query.isEmpty()) {
            query = (String) state.value("query").orElse("");
        }

        return CompletableFuture.supplyAsync(() -> {
            try {
                List<Map<String, Object>> docs = hybridRetriever.retrieve(query, TOP_K);
                log.debug("[RetrieverNode] query='{}' 召回 {} 篇", query, docs.size());
                return Map.of("retrievedDocs", docs);
            } catch (Exception e) {
                log.error("[RetrieverNode] 召回失败", e);
                return Map.of("retrievedDocs", List.of());
            }
        });
    }
}