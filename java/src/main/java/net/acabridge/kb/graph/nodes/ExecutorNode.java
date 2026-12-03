package net.acabridge.kb.graph.nodes;

import com.alibaba.cloud.ai.graph.action.AsyncNodeAction;
import com.alibaba.cloud.ai.graph.OverAllState;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import net.acabridge.kb.tools.ToolRegistry;

import java.util.*;
import java.util.concurrent.CompletableFuture;

/**
 * ExecutorNode · Plan-Execute 第二阶段（执行 plan 步骤）。
 *
 * <p>Python 对照：{@code python/src/eol_kb/graph/nodes/executor_node.py}
 */
@Slf4j
@RequiredArgsConstructor
public class ExecutorNode implements AsyncNodeAction {

    private final ToolRegistry toolRegistry;

    @Override
    public CompletableFuture<Map<String, Object>> apply(OverAllState state) {
        return CompletableFuture.supplyAsync(() -> {
            @SuppressWarnings("unchecked")
            List<Map<String, Object>> plan =
                (List<Map<String, Object>>) state.value("planSteps").orElse(List.of());
            if (plan.isEmpty()) {
                return Map.of("planError", "no_plan");
            }

            // 简化实现：找到第一个 pending 步骤
            Map<String, Object> target = null;
            for (Map<String, Object> step : plan) {
                if ("pending".equals(step.get("status"))) {
                    target = step;
                    break;
                }
            }

            if (target == null) {
                return Map.of("planExhausted", true);
            }

            target.put("status", "running");
            String tool = (String) target.get("tool");
            @SuppressWarnings("unchecked")
            Map<String, Object> args = (Map<String, Object>) target.getOrDefault("args", Map.of());

            try {
                if (tool != null && toolRegistry.has(tool)) {
                    Map<String, Object> result = toolRegistry.executeSync(tool, args);
                    target.put("result", result);
                    target.put("status", Boolean.TRUE.equals(result.get("ok")) ? "done" : "failed");
                } else {
                    target.put("status", "done");
                    target.put("result", Map.of("note", "reasoning: " + target.get("goal")));
                }
            } catch (Exception e) {
                log.error("[ExecutorNode] 失败", e);
                target.put("status", "failed");
                target.put("result", Map.of("error", e.getMessage()));
            }

            return Map.of(
                "planSteps", plan,
                "executedStepIdx", target.get("idx"),
                "auditLog", List.of(Map.of(
                    "node", "executor",
                    "stepIdx", target.get("idx"),
                    "status", target.get("status")
                ))
            );
        });
    }
}