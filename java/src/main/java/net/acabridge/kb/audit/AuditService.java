package net.acabridge.kb.audit;

import com.alibaba.fastjson2.JSON;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.scheduling.annotation.Async;
import org.springframework.stereotype.Service;
import org.springframework.web.client.RestClient;

import java.net.URI;
import java.time.LocalDateTime;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * ★ 审计服务
 *
 * <p>职责：
 * <ul>
 *   <li>MySQL：落 kb_audit_log 表（业务查询/合规审计）</li>
 *   <li>ES：写 kb_audit_log 索引（聚合分析、看板）</li>
 * </ul>
 *
 * <p>性能：{@code @Async} 异步执行，不阻塞主流程。
 *
 * <p>Python 对照：{@code python/src/eol_kb/audit/audit_service.py}
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class AuditService {

    private final AuditLogMapper auditLogMapper;

    @Value("${audit.es.url:http://127.0.0.1:9200}")
    private String esUrl;

    @Value("${audit.es.index:kb_audit_log}")
    private String esIndex;

    @Value("${audit.es.enabled:true}")
    private boolean esEnabled;

    private final RestClient restClient = RestClient.builder().build();

    /**
     * 异步落库（MySQL + ES 双写）
     */
    @Async("kbAuditExecutor")
    public void recordAsync(AuditLog log) {
        long start = System.currentTimeMillis();
        try {
            // 1. MySQL 写入
            int affected = auditLogMapper.insert(log);
            log.debug("[AuditService] MySQL 写入 id={} affected={}", log.getId(), affected);

            // 2. ES 写入（失败不影响主流程）
            if (esEnabled) {
                writeToEs(log);
            }

            log.info("[AuditService] 审计落库完成 id={} cost={}ms",
                log.getId(), System.currentTimeMillis() - start);
        } catch (Exception e) {
            log.error("[AuditService] 审计落库失败 userId={} query='{}'",
                log.getUserId(), log.getQuery(), e);
        }
    }

    /**
     * 写入 ES（走 HTTP _doc API）
     */
    private void writeToEs(AuditLog log) {
        try {
            Map<String, Object> doc = new HashMap<>();
            doc.put("id", log.getId());
            doc.put("userId", log.getUserId());
            doc.put("userName", log.getUserName());
            doc.put("source", log.getSource());
            doc.put("query", log.getQuery());
            doc.put("intent", log.getIntent());
            doc.put("relevanceScore", log.getRelevanceScore());
            doc.put("citedDocIds", log.getCitedDocIds());
            doc.put("answer", log.getAnswer());
            doc.put("humanReview", log.getHumanReview());
            doc.put("humanReviewResult", log.getHumanReviewResult());
            doc.put("humanReviewApprover", log.getHumanReviewApprover());
            doc.put("rewriteCount", log.getRewriteCount());
            doc.put("durationMs", log.getDurationMs());
            doc.put("errorMsg", log.getErrorMsg());
            doc.put("permissionDocCount", log.getPermissionDocCount());
            doc.put("createTime", log.getCreateTime() == null ? null : log.getCreateTime().toString());

            String url = String.format("%s/%s/_doc", esUrl, esIndex);
            restClient.post()
                .uri(URI.create(url))
                .body(JSON.toJSONString(doc))
                .retrieve()
                .toBodilessEntity();
        } catch (Exception e) {
            log.warn("[AuditService] ES 写入失败 id={}（不影响主流程）", log.getId(), e);
        }
    }

    /**
     * 从 State Map 构造 AuditLog（供 AuditNode 调用）
     */
    public AuditLog buildFromState(Map<String, Object> state, Long durationMs, String source) {
        AuditLog log = new AuditLog();
        log.setUserId(((Number) state.getOrDefault("userId", 0L)).longValue());
        log.setUserName((String) state.getOrDefault("userName", null));
        log.setSource(source);
        log.setQuery((String) state.getOrDefault("query", ""));
        log.setIntent((String) state.getOrDefault("intent", ""));

        Object score = state.get("avgRelevanceScore");
        log.setRelevanceScore(score == null ? null : ((Number) score).doubleValue());

        Object cited = state.get("citedDocIds");
        if (cited instanceof List<?> list) {
            log.setCitedDocIds(JSON.toJSONString(list));
        }

        log.setAnswer((String) state.getOrDefault("answer", ""));
        log.setHumanReview(Boolean.TRUE.equals(state.get("needsHumanReview")));
        log.setHumanReviewResult((String) state.getOrDefault("humanReviewResult", null));
        log.setHumanReviewApprover((String) state.getOrDefault("humanReviewApprover", null));

        Object rewriteCount = state.get("rewriteCount");
        log.setRewriteCount(rewriteCount == null ? 0 : ((Number) rewriteCount).intValue());

        log.setDurationMs(durationMs);
        log.setErrorMsg((String) state.getOrDefault("errorMsg", null));

        Object permCount = state.get("permissionDocCount");
        log.setPermissionDocCount(permCount == null ? null : ((Number) permCount).intValue());

        log.setCreateTime(LocalDateTime.now());
        return log;
    }
}
