package net.acabridge.kb.graph.nodes;

import com.alibaba.cloud.ai.graph.action.AsyncNodeAction;
import com.alibaba.cloud.ai.graph.OverAllState;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import net.acabridge.kb.audit.AuditLog;
import net.acabridge.kb.audit.AuditService;

import java.util.HashMap;
import java.util.Map;
import java.util.concurrent.CompletableFuture;

/**
 * Audit 节点 · 审计日志
 *
 * <p>职责：把全链路 state（用户/时间/问题/答案/权限校验结果/审批结果）构造为 {@link AuditLog}，
 * 调 {@link AuditService#recordAsync} 异步落 MySQL + ES。
 */
@Slf4j
@RequiredArgsConstructor
public class AuditNode implements AsyncNodeAction {

    private final AuditService auditService;

    @Override
    public CompletableFuture<Map<String, Object>> apply(OverAllState state) {
        Long startTime = ((Number) state.value("startTime").orElse(System.currentTimeMillis())).longValue();
        long durationMs = System.currentTimeMillis() - startTime;

        Map<String, Object> stateMap = new HashMap<>();
        stateMap.put("userId", state.value("userId").orElse(0L));
        stateMap.put("userName", state.value("userName").orElse(null));
        stateMap.put("query", state.value("query").orElse(""));
        stateMap.put("intent", state.value("intent").orElse(""));
        stateMap.put("avgRelevanceScore", state.value("avgRelevanceScore").orElse(null));
        stateMap.put("citedDocIds", state.value("citedDocIds").orElse(java.util.List.of()));
        stateMap.put("answer", state.value("answer").orElse(""));
        stateMap.put("needsHumanReview", state.value("needsHumanReview").orElse(false));
        stateMap.put("humanReviewResult", state.value("humanReviewResult").orElse(null));
        stateMap.put("humanReviewApprover", state.value("humanReviewApprover").orElse(null));
        stateMap.put("rewriteCount", state.value("rewriteCount").orElse(0));
        stateMap.put("permissionDocCount", state.value("permissionDocCount").orElse(null));
        stateMap.put("errorMsg", state.value("errorMsg").orElse(null));

        AuditLog auditLog = auditService.buildFromState(stateMap, durationMs, "kb_agent");
        auditService.recordAsync(auditLog);

        log.info("[AuditNode] userId={} intent={} durationMs={} auditId={}",
            auditLog.getUserId(), auditLog.getIntent(), durationMs, auditLog.getId());

        return CompletableFuture.completedFuture(Map.of(
            "auditId", auditLog.getId(),
            "auditLog", java.util.List.of(stateMap)
        ));
    }
}
