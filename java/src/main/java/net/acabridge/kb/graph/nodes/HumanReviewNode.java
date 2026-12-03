package net.acabridge.kb.graph.nodes;

import com.alibaba.cloud.ai.graph.action.AsyncNodeAction;
import com.alibaba.cloud.ai.graph.OverAllState;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import net.acabridge.kb.review.HumanReviewService;

import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;

/**
 * HumanReview 节点 · 人工确认
 *
 * <p>职责：中等相关性问题（0.3 ≤ score &lt; 0.7）转人工确认。
 *
 * <p>实现：
 * <ol>
 *   <li>构造 ReviewRequest（userId / query / 候选文档 / score）</li>
 *   <li>调 {@link HumanReviewService#waitForDecision} 阻塞等待审批结果</li>
 *   <li>把决策写回 state（approved → 进入 Writer；rejected → 走 Rewrite 重试）</li>
 * </ol>
 *
 * <p>路由：conditional edge 根据 <code>humanReviewApproved</code> 字段决定下一步。
 */
@Slf4j
@RequiredArgsConstructor
public class HumanReviewNode implements AsyncNodeAction {

    private final HumanReviewService humanReviewService;

    @Override
    public CompletableFuture<Map<String, Object>> apply(OverAllState state) {
        Long userId = ((Number) state.value("userId").orElse(0L)).longValue();
        String query = (String) state.value("query").orElse("");
        Double score = ((Number) state.value("avgRelevanceScore").orElse(0.0)).doubleValue();

        @SuppressWarnings("unchecked")
        List<Map<String, Object>> gradedDocs = (List<Map<String, Object>>)
            state.value("gradedDocs").orElse(List.of());

        HumanReviewService.ReviewRequest req = new HumanReviewService.ReviewRequest();
        req.setUserId(userId);
        req.setQuery(query);
        req.setCandidates(gradedDocs);
        req.setScore(score);

        HumanReviewService.Decision decision = humanReviewService.waitForDecision(req);

        Map<String, Object> result = new HashMap<>();
        result.put("humanReviewApproved", "approved".equals(decision.decision()));
        result.put("humanReviewApprover", decision.approver());
        result.put("humanReviewComment", decision.comment());
        result.put("humanReviewSource", decision.source());
        log.info("[HumanReviewNode] userId={} decision={} approver={}",
            userId, decision.decision(), decision.approver());

        return CompletableFuture.completedFuture(result);
    }
}
