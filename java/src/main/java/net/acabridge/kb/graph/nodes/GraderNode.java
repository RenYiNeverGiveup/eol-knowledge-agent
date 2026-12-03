package net.acabridge.kb.graph.nodes;

import com.alibaba.cloud.ai.graph.action.AsyncNodeAction;
import com.alibaba.cloud.ai.graph.OverAllState;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.ai.chat.client.ChatClient;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;

/**
 * Grader 节点 · 相关性评分
 *
 * <p>职责：对每个召回文档打相关性分（0-1），剔除 avg_score &lt; 0.3 的文档。
 */
@Slf4j
@RequiredArgsConstructor
public class GraderNode implements AsyncNodeAction {

    private final ChatClient chatClient;

    private static final String PROMPT_TEMPLATE = """
            你是文档相关性评分器。判断文档与问题的相关性，返回 0-1 的分数。

            问题：%s
            文档：%s

            只返回数字（如 0.85），不要其他内容。""";

    @Override
    public CompletableFuture<Map<String, Object>> apply(OverAllState state) {
        String query = (String) state.value("query").orElse("");
        @SuppressWarnings("unchecked")
        List<Map<String, Object>> filteredDocs = (List<Map<String, Object>>)
            state.value("filteredDocs").orElse(List.of());

        if (filteredDocs.isEmpty()) {
            return CompletableFuture.completedFuture(Map.of(
                "gradedDocs", List.of(),
                "avgRelevanceScore", 0.0
            ));
        }

        return CompletableFuture.supplyAsync(() -> {
            try {
                List<Map<String, Object>> graded = new ArrayList<>();
                double totalScore = 0;

                for (Map<String, Object> doc : filteredDocs) {
                    String content = (String) doc.getOrDefault("content", "");
                    String scoreStr = chatClient.prompt()
                        .user(PROMPT_TEMPLATE.formatted(query, content))
                        .call()
                        .content()
                        .trim();

                    double score = parseScore(scoreStr);
                    doc.put("relevanceScore", score);
                    graded.add(doc);
                    totalScore += score;
                }

                double avgScore = totalScore / graded.size();
                log.debug("[GraderNode] 评分完成 {} 篇，平均分 {}", graded.size(), avgScore);

                return Map.of(
                    "gradedDocs", graded,
                    "avgRelevanceScore", avgScore
                );
            } catch (Exception e) {
                log.error("[GraderNode] 评分失败", e);
                return Map.of(
                    "gradedDocs", filteredDocs,
                    "avgRelevanceScore", 0.5
                );
            }
        });
    }

    private double parseScore(String s) {
        try {
            double score = Double.parseDouble(s.replaceAll("[^0-9.]", ""));
            return Math.max(0, Math.min(1, score));
        } catch (Exception e) {
            return 0.5;
        }
    }
}