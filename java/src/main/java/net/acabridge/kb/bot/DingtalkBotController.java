package net.acabridge.kb.bot;

import com.alibaba.fastjson2.JSON;
import com.alibaba.fastjson2.JSONObject;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import net.acabridge.kb.controller.KnowledgeBotController;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.HashMap;
import java.util.Map;

/**
 * ★ 钉钉机器人 Webhook 入口
 *
 * <p>用户在钉钉群里 @机器人 提问，钉钉回调此接口。
 *
 * <p>钉钉机器人文档：https://open.dingtalk.com/document/orgapp/robot-overview
 *
 * <p>配置步骤：
 * <ol>
 *   <li>钉钉开发者后台 → 应用 → 机器人 → 配置消息接收 URL</li>
 *   <li>URL 填：<code>https://your-domain/kb/bot/dingtalk</code></li>
 *   <li>签名校验：<code>app_secret</code> 加签</li>
 * </ol>
 */
@Slf4j
@RestController
@RequestMapping("/kb/bot")
@RequiredArgsConstructor
public class DingtalkBotController {

    private final KnowledgeBotController knowledgeBotController;

    @Value("${kb.dingtalk.app-secret:}")
    private String appSecret;

    /**
     * 钉钉机器人消息回调（同步返回 Markdown 消息）
     */
    @PostMapping("/dingtalk")
    public JSONObject handleDingtalk(@RequestBody JSONObject payload) {
        log.info("[DingtalkBot] 收到回调 payload={}", payload);

        try {
            // 1. 签名校验（生产环境）
            // String timestamp = payload.getString("timestamp");
            // String sign = payload.getString("sign");
            // if (!verifySign(timestamp, sign, appSecret)) {
            //     return errorResponse("签名校验失败");
            // }

            // 2. 提取消息内容
            JSONObject content = payload.getJSONObject("content");
            String text = content == null ? "" : content.getString("text").trim();
            String senderId = payload.getString("senderId");
            String senderNick = payload.getString("senderNick");

            // 3. @机器人 前缀处理（"@XXX 帮我查年假"）
            String query = text.replaceAll("@\\S+\\s*", "").trim();
            if (query.isEmpty()) {
                return markdownResponse(senderNick + "，请问您想问什么？");
            }

            // 4. 调知识库问答
            KnowledgeBotController.AskRequest req = new KnowledgeBotController.AskRequest();
            req.setUserId(Long.parseLong(senderId));
            req.setQuery(query);
            KnowledgeBotController.AskResponse resp = knowledgeBotController.askInternal(req);

            // 5. 构造 Markdown 回复
            String markdown = buildMarkdown(senderNick, resp);
            return markdownResponse(markdown);
        } catch (Exception e) {
            log.error("[DingtalkBot] 处理失败", e);
            return markdownResponse("抱歉，答案生成失败：" + e.getMessage());
        }
    }

    private String buildMarkdown(String nick, KnowledgeBotController.AskResponse resp) {
        StringBuilder sb = new StringBuilder();
        sb.append("### 🤖 ").append(nick).append(" 的答案\n\n");
        sb.append(resp.getAnswer()).append("\n\n");
        sb.append("---\n");
        sb.append("**意图分类**：").append(resp.getIntent()).append("\n");
        sb.append("**响应耗时**：").append(resp.getDurationMs()).append(" ms\n");
        if (resp.getCitedDocIds() != null && !resp.getCitedDocIds().isEmpty()) {
            sb.append("**引用文档**：").append(resp.getCitedDocIds().size()).append(" 篇\n");
        }
        return sb.toString();
    }

    private JSONObject markdownResponse(String markdown) {
        JSONObject resp = new JSONObject();
        resp.put("msgtype", "markdown");
        JSONObject markdownObj = new JSONObject();
        markdownObj.put("title", "知识库问答");
        markdownObj.put("text", markdown);
        resp.put("markdown", markdownObj);
        return resp;
    }
}