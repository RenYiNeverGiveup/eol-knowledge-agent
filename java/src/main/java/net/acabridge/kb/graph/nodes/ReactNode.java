package net.acabridge.kb.graph.nodes;

import com.alibaba.cloud.ai.graph.action.AsyncNodeAction;
import com.alibaba.cloud.ai.graph.OverAllState;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import net.acabridge.kb.tools.ToolRegistry;

import java.util.*;
import java.util.concurrent.CompletableFuture;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * ReactNode · ReAct Agent 节点（Java 端）
 *
 * <p>与 Python 端 ReactNode 双端同构：
 * <pre>
 * Thought: ...
 * Action: tool_name({...})
 *   或
 * Final Answer: ...
 * </pre>
 *
 * <p>关键差异：Java 端用正则解析 LLM 输出（Python 端用 ast/re）。
 * <p>Python 对照：{@code python/src/eol_kb/graph/nodes/react_node.py}
 */
@Slf4j
@RequiredArgsConstructor
public class ReactNode implements AsyncNodeAction {

    private final org.springframework.ai.chat.client.ChatClient chatClient;
    private final ToolRegistry toolRegistry;
    private final int maxSteps = 6;
    private final int loopThreshold = 3;

    private static final Pattern ACTION_PATTERN =
        Pattern.compile("Action:\\s*(\\w+)\\s*\\((.*)\\)\\s*$", Pattern.DOTALL);
    private static final Pattern FINAL_PATTERN =
        Pattern.compile("Final Answer:\\s*(.+)$", Pattern.DOTALL);
    private static final Pattern THOUGHT_PATTERN =
        Pattern.compile("Thought:\\s*(.+?)(?=\\n|Action:|$)", Pattern.DOTALL);

    private static final String SYSTEM_PROMPT = """
        你是 ReAct Agent，通过 Thought → Action → Observation 循环解决用户问题。

        ★ 输出格式（严格遵守）：
        Thought: <你的思考>
        Action: <工具名>(<参数 JSON 格式>)

        或
        Thought: 我已经收集了足够信息
        Final Answer: <最终答案>
        """;

    @Override
    public CompletableFuture<Map<String, Object>> apply(OverAllState state) {
        return CompletableFuture.supplyAsync(() -> {
            String query = (String) state.value("query").orElse("");
            @SuppressWarnings("unchecked")
            List<Map<String, Object>> history =
                (List<Map<String, Object>>) state.value("chatHistory").orElse(List.of());

            List<Map<String, Object>> steps = new ArrayList<>();
            List<String> visitedActions = new ArrayList<>();
            String finalAnswer = "";
            boolean success = false;

            for (int stepIdx = 0; stepIdx < maxSteps; stepIdx++) {
                // 渲染 history
                String historyRendered = renderHistory(steps);
                String userPrompt = String.format(
                    "用户问题：%s\n\n历史步骤：\n%s\n\n下一步：",
                    query, historyRendered.isEmpty() ? "（暂无）" : historyRendered
                );

                // 调 LLM
                String llmOutput;
                try {
                    llmOutput = chatClient.prompt()
                        .system(SYSTEM_PROMPT)
                        .user(userPrompt)
                        .call()
                        .content();
                } catch (Exception e) {
                    log.error("[ReactNode] LLM 调用失败", e);
                    return Map.of(
                        "answer", "ReAct LLM 调用失败: " + e.getMessage(),
                        "agentMode", "react",
                        "agentHistory", steps,
                        "visitedActions", visitedActions,
                        "auditLog", List.of(Map.of("node", "react", "error", e.getMessage()))
                    );
                }

                // 解析
                ParsedAction parsed = parseOutput(llmOutput);
                Map<String, Object> step = new LinkedHashMap<>();
                step.put("step", stepIdx + 1);
                step.put("thought", parsed.thought);
                step.put("actionName", parsed.actionName != null ? parsed.actionName : "");
                step.put("actionArgs", parsed.actionArgs != null ? parsed.actionArgs : Map.of());

                // Final Answer
                if (parsed.finalAnswer != null) {
                    finalAnswer = parsed.finalAnswer;
                    step.put("observation", "[final]");
                    success = true;
                    steps.add(step);
                    break;
                }

                // 循环检测
                if (parsed.actionName != null) {
                    visitedActions.add(parsed.actionName);
                    if (visitedActions.size() >= loopThreshold * 2) {
                        List<String> tail = visitedActions.subList(
                            visitedActions.size() - loopThreshold, visitedActions.size()
                        );
                        List<String> prev = visitedActions.subList(
                            visitedActions.size() - loopThreshold * 2,
                            visitedActions.size() - loopThreshold
                        );
                        if (tail.equals(prev)) {
                            log.warn("[ReactNode] 循环检测：连续 {} 次 {}", loopThreshold, parsed.actionName);
                            step.put("error", "loop_detected");
                            step.put("observation", "[loop detected]");
                            steps.add(step);
                            finalAnswer = "Agent 检测到循环，强制终止。";
                            success = false;
                            break;
                        }
                    }
                }

                // 执行 Tool
                if (parsed.actionName != null) {
                    try {
                        Map<String, Object> result = toolRegistry.executeSync(
                            parsed.actionName, parsed.actionArgs
                        );
                        step.put("observation", result);
                    } catch (Exception e) {
                        step.put("error", e.getMessage());
                        step.put("observation", Map.of("error", e.getMessage()));
                    }
                }
                steps.add(step);
            }

            if (finalAnswer.isEmpty()) {
                finalAnswer = "Agent 在最大步数内未得出最终答案。";
            }

            return Map.of(
                "answer", finalAnswer,
                "agentMode", "react",
                "agentHistory", steps,
                "visitedActions", visitedActions,
                "auditLog", List.of(Map.of(
                    "node", "react",
                    "success", success,
                    "totalSteps", steps.size()
                ))
            );
        });
    }

    private static String renderHistory(List<Map<String, Object>> steps) {
        StringBuilder sb = new StringBuilder();
        for (Map<String, Object> s : steps) {
            sb.append("Step ").append(s.get("step")).append(":\n");
            sb.append("  Thought: ").append(s.get("thought")).append("\n");
            if (s.get("actionName") != null && !((String) s.get("actionName")).isEmpty()) {
                sb.append("  Action: ").append(s.get("actionName")).append("(")
                  .append(s.get("actionArgs")).append(")\n");
            }
            if (s.get("observation") != null) {
                sb.append("  Observation: ").append(s.get("observation")).append("\n");
            }
        }
        return sb.toString();
    }

    private static ParsedAction parseOutput(String text) {
        ParsedAction p = new ParsedAction();
        Matcher tm = THOUGHT_PATTERN.matcher(text);
        if (tm.find()) p.thought = tm.group(1).trim();

        Matcher fm = FINAL_PATTERN.matcher(text);
        if (fm.find()) {
            p.finalAnswer = fm.group(1).trim();
            return p;
        }

        Matcher am = ACTION_PATTERN.matcher(text);
        if (am.find()) {
            p.actionName = am.group(1).trim();
            String argsStr = am.group(2).trim();
            // 简化：直接当字符串 args（生产用 Jackson 解析）
            p.actionArgs = Map.of("_raw", argsStr);
        }
        return p;
    }

    private static class ParsedAction {
        String thought;
        String actionName;
        Map<String, Object> actionArgs;
        String finalAnswer;
    }
}