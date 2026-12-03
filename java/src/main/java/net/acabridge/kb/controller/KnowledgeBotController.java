package net.acabridge.kb.controller;

import com.alibaba.cloud.ai.graph.CompiledGraph;
import com.alibaba.cloud.ai.graph.OverAllState;
import lombok.Data;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import net.acabridge.common.response.ResponseBody;
import net.acabridge.kb.graph.KnowledgeGraph;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.HashMap;
import java.util.Map;

/**
 * 知识库问答主入口
 *
 * <p>接收 IM bot（钉钉/飞书）的消息，调用 LangGraph 状态机处理问答。
 */
@Slf4j
@RestController
@RequestMapping("/kb")
@RequiredArgsConstructor
public class KnowledgeBotController {

    private final CompiledGraph knowledgeCompiledGraph;

    /**
     * 同步问答接口（钉钉机器人 / 飞书机器人 / Web 端调用）
     */
    @PostMapping("/ask")
    public ResponseBody<AskResponse> ask(@RequestBody AskRequest req) {
        try {
            AskResponse resp = askInternal(req);
            return ResponseBody.success(resp);
        } catch (Exception e) {
            log.error("[KnowledgeBotController] 问答失败", e);
            return ResponseBody.failed("问答失败: " + e.getMessage());
        }
    }

    /**
     * 内部直接调用入口（钉钉/飞书机器人用，避免 ResponseBody 二次解包）
     */
    public AskResponse askInternal(AskRequest req) {
        long start = System.currentTimeMillis();
        Map<String, Object> input = new HashMap<>();
        input.put("userId", req.getUserId());
        input.put("query", req.getQuery());
        input.put("chatHistory", req.getChatHistory() == null ? java.util.List.of() : req.getChatHistory());
        input.put("startTime", start);

        OverAllState finalState = knowledgeCompiledGraph.invoke(input);

        AskResponse resp = new AskResponse();
        resp.setAnswer((String) finalState.value("answer").orElse(""));
        resp.setIntent((String) finalState.value("intent").orElse(""));
        resp.setCitedDocIds((java.util.List<Long>) finalState.value("citedDocIds").orElse(java.util.List.of()));
        resp.setDurationMs(System.currentTimeMillis() - start);

        log.info("[KnowledgeBotController] userId={} intent={} durationMs={}",
            req.getUserId(), resp.getIntent(), resp.getDurationMs());
        return resp;
    }

    /**
     * 流式问答（SSE）
     *
     * <p>TODO: 接入 ServerSentEvent，分阶段推送：intent → docs → answer
     */
    @Data
    public static class AskRequest {
        private Long userId;
        private String query;
        private java.util.List<Map<String, Object>> chatHistory;
    }

    @Data
    public static class AskResponse {
        private String answer;
        private String intent;
        private java.util.List<Long> citedDocIds;
        private Long durationMs;
    }
}