package net.acabridge.kb.graph.nodes;

import com.alibaba.cloud.ai.graph.action.AsyncNodeAction;
import com.alibaba.cloud.ai.graph.OverAllState;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.ai.chat.client.ChatClient;

import java.util.Map;
import java.util.concurrent.CompletableFuture;

/**
 * Rewrite 节点 · Query 改写
 *
 * <p>职责：相关性低时改写 query 重试，最多 3 次防止死循环。
 */
@Slf4j
@RequiredArgsConstructor
public class RewriteNode implements AsyncNodeAction {

    private final ChatClient chatClient;

    private static final int MAX_REWRITE_COUNT = 3;

    private static final String PROMPT_TEMPLATE = """
            你是 Query 改写助手。原问题检索效果不佳，请改写为更清晰、更可能命中知识库的问题。

            原问题：%s
            历史重写：%s

            只返回改写后的问题，不要其他内容。""";

    @Override
    public CompletableFuture<Map<String, Object>> apply(OverAllState state) {
        String originalQuery = (String) state.value("query").orElse("");
        String prevRewrite = (String) state.value("rewrittenQuery").orElse("");
        Integer count = ((Number) state.value("rewriteCount").orElse(0)).intValue();

        if (count >= MAX_REWRITE_COUNT) {
            log.warn("[RewriteNode] 重写次数超限 ({}), 跳过", count);
            return CompletableFuture.completedFuture(Map.of(
                "rewrittenQuery", prevRewrite.isEmpty() ? originalQuery : prevRewrite
            ));
        }

        return CompletableFuture.supplyAsync(() -> {
            try {
                String rewritten = chatClient.prompt()
                    .user(PROMPT_TEMPLATE.formatted(originalQuery, prevRewrite))
                    .call()
                    .content()
                    .trim();

                log.debug("[RewriteNode] 第 {} 次: '{}' → '{}'", count + 1, originalQuery, rewritten);
                return Map.of(
                    "rewrittenQuery", rewritten,
                    "rewriteCount", count + 1
                );
            } catch (Exception e) {
                log.error("[RewriteNode] 改写失败", e);
                return Map.of(
                    "rewrittenQuery", originalQuery,
                    "rewriteCount", count + 1
                );
            }
        });
    }
}