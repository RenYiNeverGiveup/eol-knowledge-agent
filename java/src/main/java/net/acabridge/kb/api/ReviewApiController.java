package net.acabridge.kb.api;

import lombok.Data;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import net.acabridge.common.response.ResponseBody;
import net.acabridge.kb.review.HumanReviewService;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;

/**
 * 人工审批 REST 接口
 *
 * <p>钉钉/飞书机器人回调审批消息 → 转 <code>POST /kb/review/decide</code>。
 */
@Slf4j
@RestController
@RequestMapping("/kb/review")
@RequiredArgsConstructor
public class ReviewApiController {

    private final HumanReviewService humanReviewService;

    /**
     * 提交审批决策
     */
    @PostMapping("/decide")
    public ResponseBody<Void> decide(@RequestBody DecideRequest req) {
        log.info("[ReviewApiController] reviewId={} decision={} approver={}",
            req.getReviewId(), req.getDecision(), req.getApprover());
        humanReviewService.submitDecision(
            req.getReviewId(),
            req.getDecision(),
            req.getApprover(),
            req.getComment()
        );
        return ResponseBody.success();
    }

    /**
     * 查询待审批列表
     */
    @PostMapping("/pending")
    public ResponseBody<List<String>> pending() {
        return ResponseBody.success(humanReviewService.listPending());
    }

    @Data
    public static class DecideRequest {
        private String reviewId;
        private String decision; // approved / rejected
        private String approver;
        private String comment;
    }
}
