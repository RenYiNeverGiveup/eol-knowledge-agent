package net.acabridge.kb.graph;

import com.alibaba.cloud.ai.graph.OverAllState;
import lombok.Data;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;

/**
 * 状态机共享状态：Python / Java 双端同构
 *
 * <p>字段命名严格对齐 Python 端 {@code KnowledgeState}（camelCase / 下划线兼容）。
 * <p>设计文档：{@code shared/STATE_MACHINE.md}
 */
@Data
public class KnowledgeState {

    // ===== 用户上下文 =====
    private Long userId;
    private List<String> userRoleKeys;
    private List<String> userPerms;
    private List<Long> userDeptIds;

    // ===== 输入 =====
    private String query;
    private List<Map<String, Object>> chatHistory;

    // ===== Router =====
    private String intent;

    // ===== Rewrite =====
    private String rewrittenQuery;
    private Integer rewriteCount;

    // ===== 召回 =====
    private List<Map<String, Object>> retrievedDocs;

    // ===== 权限过滤 =====
    private List<Map<String, Object>> filteredDocs;

    // ===== Grader =====
    private List<Map<String, Object>> gradedDocs;
    private Double avgRelevanceScore;

    // ===== Human-in-the-Loop =====
    private Boolean needsHumanReview;
    private String humanReviewResult;

    // ===== 输出 =====
    private String answer;
    private List<Long> citedDocIds;

    // ===== 审计 =====
    private List<Map<String, Object>> toolCalls;
    private List<Map<String, Object>> auditLog;
    private Long startTime;

    // ★ ===== v2 Agentic 扩展（与 Python 端 KnowledgeState 对齐）=====
    private String agentMode;                                     // "react" / "plan_execute" / null
    private List<Map<String, Object>> planSteps;                 // Plan-Execute 的 plan
    private Boolean planExhausted;
    private Integer executedStepIdx;
    private Integer replanCount;
    private String planError;
    private List<String> visitedActions;                         // ReAct 循环检测用
    private List<Map<String, Object>> agentHistory;               // ReAct/Plan-Execute 每步记录

    /**
     * 转换为 Spring AI Alibaba Graph 的 OverAllState
     */
    public OverAllState toOverAllState() {
        OverAllState state = new OverAllState();
        state.input(Map.of(
            "userId", userId == null ? 0L : userId,
            "userRoleKeys", userRoleKeys == null ? List.of() : userRoleKeys,
            "userPerms", userPerms == null ? List.of() : userPerms,
            "userDeptIds", userDeptIds == null ? List.of() : userDeptIds,
            "query", query == null ? "" : query,
            "chatHistory", chatHistory == null ? List.of() : chatHistory,
            "intent", intent == null ? "" : intent,
            "rewrittenQuery", rewrittenQuery == null ? "" : rewrittenQuery,
            "rewriteCount", rewriteCount == null ? 0 : rewriteCount,
            "retrievedDocs", retrievedDocs == null ? List.of() : retrievedDocs,
            "filteredDocs", filteredDocs == null ? List.of() : filteredDocs,
            "gradedDocs", gradedDocs == null ? List.of() : gradedDocs,
            "avgRelevanceScore", avgRelevanceScore == null ? 0.0 : avgRelevanceScore,
            "needsHumanReview", needsHumanReview != null && needsHumanReview,
            "humanReviewResult", humanReviewResult == null ? "" : humanReviewResult,
            "answer", answer == null ? "" : answer,
            "citedDocIds", citedDocIds == null ? List.of() : citedDocIds,
            "toolCalls", toolCalls == null ? new ArrayList<>() : toolCalls,
            "auditLog", auditLog == null ? new ArrayList<>() : auditLog,
            "startTime", startTime == null ? System.currentTimeMillis() : startTime,
            // ★ v2 Agentic 字段
            "agentMode", agentMode == null ? "" : agentMode,
            "planSteps", planSteps == null ? new ArrayList<>() : planSteps,
            "planExhausted", planExhausted != null && planExhausted,
            "executedStepIdx", executedStepIdx == null ? -1 : executedStepIdx,
            "replanCount", replanCount == null ? 0 : replanCount,
            "planError", planError == null ? "" : planError,
            "visitedActions", visitedActions == null ? new ArrayList<>() : visitedActions,
            "agentHistory", agentHistory == null ? new ArrayList<>() : agentHistory
        ));
        return state;
    }

    /**
     * 从 OverAllState 反序列化（节点执行后用）
     */
    @SuppressWarnings("unchecked")
    public static KnowledgeState fromOverAllState(OverAllState state) {
        KnowledgeState s = new KnowledgeState();
        s.userId = ((Number) state.value("userId").orElse(0L)).longValue();
        s.userRoleKeys = (List<String>) state.value("userRoleKeys").orElse(List.of());
        s.userPerms = (List<String>) state.value("userPerms").orElse(List.of());
        s.userDeptIds = (List<Long>) state.value("userDeptIds").orElse(List.of());
        s.query = (String) state.value("query").orElse("");
        s.chatHistory = (List<Map<String, Object>>) state.value("chatHistory").orElse(List.of());
        s.intent = (String) state.value("intent").orElse("");
        s.rewrittenQuery = (String) state.value("rewrittenQuery").orElse("");
        s.rewriteCount = ((Number) state.value("rewriteCount").orElse(0)).intValue();
        s.retrievedDocs = (List<Map<String, Object>>) state.value("retrievedDocs").orElse(List.of());
        s.filteredDocs = (List<Map<String, Object>>) state.value("filteredDocs").orElse(List.of());
        s.gradedDocs = (List<Map<String, Object>>) state.value("gradedDocs").orElse(List.of());
        s.avgRelevanceScore = ((Number) state.value("avgRelevanceScore").orElse(0.0)).doubleValue();
        s.needsHumanReview = (Boolean) state.value("needsHumanReview").orElse(false);
        s.humanReviewResult = (String) state.value("humanReviewResult").orElse("");
        s.answer = (String) state.value("answer").orElse("");
        s.citedDocIds = (List<Long>) state.value("citedDocIds").orElse(List.of());
        s.toolCalls = (List<Map<String, Object>>) state.value("toolCalls").orElse(new ArrayList<>());
        s.auditLog = (List<Map<String, Object>>) state.value("auditLog").orElse(new ArrayList<>());
        s.startTime = ((Number) state.value("startTime").orElse(System.currentTimeMillis())).longValue();
        // ★ v2 Agentic 字段反序列化
        s.agentMode = (String) state.value("agentMode").orElse("");
        s.planSteps = (List<Map<String, Object>>) state.value("planSteps").orElse(new ArrayList<>());
        s.planExhausted = (Boolean) state.value("planExhausted").orElse(false);
        s.executedStepIdx = ((Number) state.value("executedStepIdx").orElse(-1)).intValue();
        s.replanCount = ((Number) state.value("replanCount").orElse(0)).intValue();
        s.planError = (String) state.value("planError").orElse("");
        s.visitedActions = (List<String>) state.value("visitedActions").orElse(new ArrayList<>());
        s.agentHistory = (List<Map<String, Object>>) state.value("agentHistory").orElse(new ArrayList<>());
        return s;
    }
}