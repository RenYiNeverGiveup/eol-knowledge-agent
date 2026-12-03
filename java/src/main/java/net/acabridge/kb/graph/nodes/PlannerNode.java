package net.acabridge.kb.graph.nodes;

import com.alibaba.cloud.ai.graph.action.AsyncNodeAction;
import com.alibaba.cloud.ai.graph.OverAllState;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.ai.chat.client.ChatClient;

import java.util.*;
import java.util.concurrent.CompletableFuture;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * PlannerNode · Plan-Execute 第一阶段（生成 plan）。
 *
 * <p>Python 对照：{@code python/src/eol_kb/graph/nodes/planner_node.py}
 */
@Slf4j
@RequiredArgsConstructor
public class PlannerNode implements AsyncNodeAction {

    private final ChatClient chatClient;
    private final net.acabridge.kb.tools.ToolRegistry toolRegistry;

    private static final Pattern JSON_PATTERN = Pattern.compile("\\{[\\s\\S]*\\}");

    private static final String PLANNER_PROMPT = """
        你是 Plan-Execute Agent 的 Planner。

        ★ 任务：把用户问题拆解成 3-6 个可执行步骤。

        ★ 输出格式（严格 JSON）：
        {
          "plan": [
            {"idx": 1, "goal": "...", "tool": "工具名或null", "args": {}, "depends_on": []}
          ]
        }

        可用工具：
        %s

        用户问题：%s
        """;

    @Override
    public CompletableFuture<Map<String, Object>> apply(OverAllState state) {
        return CompletableFuture.supplyAsync(() -> {
            String query = (String) state.value("query").orElse("");
            String toolDesc = String.join("\n",
                toolRegistry.listSchemas().stream()
                    .map(s -> "- " + s.getName() + ": " + s.getDescription())
                    .toArray(String[]::new)
            );

            String prompt = String.format(PLANNER_PROMPT, toolDesc, query);
            try {
                String response = chatClient.prompt().user(prompt).call().content();
                Matcher m = JSON_PATTERN.matcher(response);
                if (!m.find()) {
                    return Map.of("planSteps", List.of(), "planError", "no_json");
                }
                // 简化处理：直接保存原始 JSON 字符串，由 Executor 解析
                List<Map<String, Object>> steps = new ArrayList<>();
                steps.add(Map.of("_rawJson", m.group(0), "status", "pending"));

                return Map.of(
                    "planSteps", steps,
                    "agentMode", "plan_execute",
                    "auditLog", List.of(Map.of("node", "planner"))
                );
            } catch (Exception e) {
                log.error("[PlannerNode] 失败", e);
                return Map.of("planSteps", List.of(), "planError", e.getMessage());
            }
        });
    }
}