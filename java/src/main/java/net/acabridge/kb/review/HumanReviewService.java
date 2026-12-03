package net.acabridge.kb.review;

import com.alibaba.fastjson2.JSON;
import com.alibaba.fastjson2.JSONObject;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.redisson.api.RBucket;
import org.redisson.api.RedissonClient;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Service;

import java.time.Duration;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.concurrent.CompletableFuture;
import java.util.concurrent.ExecutionException;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.TimeoutException;

/**
 * ★ HumanReview 服务 · Redis Pub/Sub 实现
 *
 * <p>流程：
 * <ol>
 *   <li>notifyReview：写 Redis 缓存 + Pub channel <code>kb:review:notify</code>（审批群订阅）</li>
 *   <li>审批人通过 <code>POST /kb/review/decide</code> 提交决策</li>
 *   <li>submitDecision：Pub channel <code>kb:review:decision:{reviewId}</code></li>
 *   <li>waitForDecision：阻塞订阅 decision channel，带超时</li>
 * </ol>
 *
 * <p>Python 对照：{@code python/src/eol_kb/review/human_review_service.py}
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class HumanReviewService {

    private final RedissonClient redissonClient;

    @Value("${kb.review.timeout-seconds:300}")
    private int timeoutSeconds;

    @Value("${kb.review.approval-chat-id:}")
    private String approvalChatId;

    private static final String NOTIFY_CHANNEL = "kb:review:notify";
    private static final String DECISION_CHANNEL_PREFIX = "kb:review:decision:";
    private static final String PENDING_KEY_PREFIX = "kb:review:pending:";
    private static final Duration PENDING_TTL = Duration.ofHours(2);

    /**
     * 发审批通知 + 写 pending 缓存 + 阻塞等决策
     *
     * @return 决策结果（approved / rejected / timeout）
     */
    public Decision waitForDecision(ReviewRequest req) {
        String reviewId = UUID.randomUUID().toString().replace("-", "").substring(0, 16);

        // 1. 写 pending 缓存（含 query / 候选文档 / 发起人，供审批人查看）
        RBucket<String> bucket = redissonClient.getBucket(PENDING_KEY_PREFIX + reviewId);
        bucket.set(JSON.toJSONString(req), PENDING_TTL);

        // 2. Pub 通知到审批群（钉钉/飞书机器人订阅）
        JSONObject notify = new JSONObject();
        notify.put("reviewId", reviewId);
        notify.put("userId", req.getUserId());
        notify.put("query", req.getQuery());
        notify.put("candidates", req.getCandidates());
        notify.put("approvalChatId", approvalChatId);
        notify.put("pendingKey", PENDING_KEY_PREFIX + reviewId);
        redissonClient.getTopic(NOTIFY_CHANNEL).publish(notify.toJSONString());

        log.info("[HumanReviewService] 发起审批 reviewId={} userId={} query='{}' candidates={}",
            reviewId, req.getUserId(), req.getQuery(), req.getCandidates() == null ? 0 : req.getCandidates().size());

        // 3. 阻塞订阅 decision channel（带超时）
        String decisionChannel = DECISION_CHANNEL_PREFIX + reviewId;
        CompletableFuture<JSONObject> future = new CompletableFuture<>();

        int listenerId = redissonClient.getTopic(decisionChannel).subscribe((channel, msg) -> {
            try {
                JSONObject payload = JSON.parseObject(msg);
                future.complete(payload);
            } catch (Exception e) {
                log.error("[HumanReviewService] 解析决策失败 reviewId={} msg={}", reviewId, msg, e);
            }
        });

        try {
            JSONObject payload = future.get(timeoutSeconds, TimeUnit.SECONDS);
            String decision = payload.getString("decision");
            String comment = payload.getString("comment");
            String approver = payload.getString("approver");
            log.info("[HumanReviewService] 收到决策 reviewId={} decision={} approver={} comment='{}'",
                reviewId, decision, approver, comment);
            return new Decision(decision, approver, comment, "received");
        } catch (TimeoutException e) {
            log.warn("[HumanReviewService] 审批超时 reviewId={} timeoutSeconds={}", reviewId, timeoutSeconds);
            return new Decision("timeout", null, "审批超时自动放行", "auto_approved_on_timeout");
        } catch (InterruptedException | ExecutionException e) {
            log.error("[HumanReviewService] 等待决策异常 reviewId={}", reviewId, e);
            Thread.currentThread().interrupt();
            return new Decision("error", null, e.getMessage(), "error");
        } finally {
            redissonClient.getTopic(decisionChannel).removeListener(listenerId);
            // 决策到达后清理 pending 缓存
            redissonClient.getBucket(PENDING_KEY_PREFIX + reviewId).delete();
        }
    }

    /**
     * 提交决策（由 REST Controller 调用）
     */
    public void submitDecision(String reviewId, String decision, String approver, String comment) {
        JSONObject payload = new JSONObject();
        payload.put("reviewId", reviewId);
        payload.put("decision", decision); // approved / rejected
        payload.put("approver", approver);
        payload.put("comment", comment);
        payload.put("timestamp", System.currentTimeMillis());

        redissonClient.getTopic(DECISION_CHANNEL_PREFIX + reviewId).publish(payload.toJSONString());
        log.info("[HumanReviewService] 提交决策 reviewId={} decision={} approver={}",
            reviewId, decision, approver);
    }

    /**
     * 查询待审批（供前端审批中心拉取）
     */
    public List<String> listPending() {
        // 简化：扫描 PENDING_KEY_PREFIX（生产建议维护 ZSet）
        return redissonClient.getKeys().getKeysByPattern(PENDING_KEY_PREFIX + "*").stream()
            .map(key -> {
                RBucket<String> bucket = redissonClient.getBucket(key);
                return bucket.get();
            })
            .filter(v -> v != null)
            .toList();
    }

    @lombok.Data
    public static class ReviewRequest {
        private Long userId;
        private String query;
        private List<Map<String, Object>> candidates;
        private Double score;
    }

    public record Decision(String decision, String approver, String comment, String source) {}
}
