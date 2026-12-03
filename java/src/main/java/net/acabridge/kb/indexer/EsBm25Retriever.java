package net.acabridge.kb.indexer;

import co.elastic.clients.elasticsearch.ElasticsearchClient;
import co.elastic.clients.elasticsearch._types.query_dsl.Query;
import co.elastic.clients.elasticsearch.core.SearchResponse;
import co.elastic.clients.elasticsearch.core.search.Hit;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import java.io.IOException;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * Elasticsearch BM25 关键词检索器
 *
 * <p>负责第一阶段召回：精确关键词匹配（型号 / 编号 / 人名 / 缩写等）。
 *
 * <p>索引设计：
 * <ul>
 *   <li>索引名：<code>kb_document_chunk</code></li>
 *   <li>字段：docId / source / title / content / visibleDeptIds / securityLevel / requiredPerms</li>
 *   <li>分词：ik_max_word（中文）/ standard（英文）</li>
 * </ul>
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class EsBm25Retriever {

    private final ElasticsearchClient esClient;

    @Value("${kb.es.index:kb_document_chunk}")
    private String indexName;

    /**
     * BM25 召回
     *
     * @param query 查询文本
     * @param topK  返回数量
     * @return 召回结果列表（按 _score 降序）
     */
    public List<Map<String, Object>> search(String query, int topK) {
        try {
            SearchResponse<Map> response = esClient.search(s -> s
                    .index(indexName)
                    .size(topK)
                    .query(q -> q
                        .multiMatch(m -> m
                            .query(query)
                            .fields("title^3", "content")
                            .type(co.elastic.clients.elasticsearch._types.query_dsl.TextQueryType.BestFields)
                        )
                    ),
                Map.class
            );

            List<Map<String, Object>> results = new ArrayList<>();
            for (Hit<Map> hit : response.hits().hits()) {
                Map<String, Object> source = hit.source();
                if (source == null) continue;

                Map<String, Object> doc = new HashMap<>(source);
                doc.put("docId", source.get("docId"));
                doc.put("title", source.get("title"));
                doc.put("content", source.get("content"));
                doc.put("score", hit.score());
                doc.put("permission", Map.of(
                    "visibleDeptIds", source.getOrDefault("visibleDeptIds", List.of()),
                    "securityLevel", source.getOrDefault("securityLevel", "internal"),
                    "requiredPerms", source.getOrDefault("requiredPerms", List.of())
                ));
                doc.put("bm25Rank", results.size() + 1);
                results.add(doc);
            }

            log.debug("[EsBm25Retriever] query='{}' 命中 {} 篇", query, results.size());
            return results;
        } catch (IOException e) {
            log.error("[EsBm25Retriever] ES 搜索失败", e);
            return List.of();
        }
    }

    /**
     * 索引文档（同步时调用）
     */
    public void indexDocument(Map<String, Object> doc) {
        try {
            esClient.index(i -> i
                .index(indexName)
                .id(String.valueOf(doc.get("docId")))
                .document(doc)
            );
        } catch (IOException e) {
            log.error("[EsBm25Retriever] 索引文档失败 docId={}", doc.get("docId"), e);
        }
    }
}