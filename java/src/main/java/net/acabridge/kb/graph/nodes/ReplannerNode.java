package net.acabridge.kb.graph.nodes;

import com.alibaba.cloud.ai.graph.action.AsyncNodeAction;
import com.alibaba.cloud.ai.graph.OverAllState;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.ai.chat.client.ChatClient;

import java.util.*;
import java.util.concurrent.CompletableFuture;

/**
 * ReplannerNode · Plan-Execute 第三阶段（动态调整 plan）。
 *
 * <p>Python 对照：{@code python/src/eol_kb/graph/nodes/replanner_node.py}
 */
@Slf4j
@RequiredArgsConstructor
public class ReplannerNode implements AsyncNodeAction {

    private final ChatClient chatClient;
    private final int replanInterval = 2;

    @Override
    public CompletableFuture<Map<String, Object>> apply(OverAllState state) {
        return CompletableFuture.supplyAsync(() -> {
            @SuppressWarnings("unchecked")
            List<Map<String, Object>> plan =
                (List<Map<String, Object>>) state.value("planSteps").orElse(List.of());

            int executedCount = 0;
            for (Map<String, Object> s : plan) {
                String status = (String) s.get("status");
                if ("done".equals(status) || "failed".equals(status) || "skipped".equals(status)) {
                    executedCount++;
                }
            }

            // 简化：每 N 步返回空（不实际改 plan）
            if (executedCount == 0 || executedCount % replanInterval != 0) {
                return Map.of();
            }

            return Map.of(
                "replanCount", ((Number) state.value("replanCount").orElse(0)).intValue() + 1,
                "auditLog", List.of(Map.of("node", "replanner", "executedCount", executedCount))
            );
        });
    }
}