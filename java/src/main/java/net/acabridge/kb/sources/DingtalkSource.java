package net.acabridge.kb.sources;

import com.alibaba.fastjson2.JSONArray;
import com.alibaba.fastjson2.JSONObject;
import lombok.extern.slf4j.Slf4j;
import net.acabridge.kb.permission.DocumentPermission;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;
import org.springframework.web.client.RestClient;

import java.net.URI;
import java.time.Instant;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.concurrent.TimeUnit;

/**
 * 钉钉文档源适配器
 *
 * <p>API 文档：https://open.dingtalk.com/document/orgapp/obtain-document-list
 *
 * <p>权限模型：钉钉文档继承部门/角色权限，通过 OpenAPI 读取可见范围。
 */
@Slf4j
@Component
public class DingtalkSource implements DocumentSource {

    @Value("${kb.dingtalk.app-key:}")
    private String appKey;

    @Value("${kb.dingtalk.app-secret:}")
    private String appSecret;

    private static final String TOKEN_URL = "https://oapi.dingtalk.com/gettoken";
    private static final String DOC_LIST_URL = "https://oapi.dingtalk.com/topapi/doc/list";

    private volatile String cachedToken = null;
    private volatile long tokenExpiresAt = 0L;

    private final RestClient restClient = RestClient.builder().build();

    @Override
    public String sourceName() {
        return "dingtalk";
    }

    private String getAccessToken() {
        long now = System.currentTimeMillis();
        if (cachedToken != null && now < tokenExpiresAt) return cachedToken;
        try {
            String url = TOKEN_URL + "?appkey=" + appKey + "&appsecret=" + appSecret;
            JSONObject resp = restClient.get().uri(URI.create(url)).retrieve().body(JSONObject.class);
            if (resp != null && resp.getInteger("errcode") == 0) {
                cachedToken = resp.getString("access_token");
                tokenExpiresAt = now + TimeUnit.SECONDS.toMillis(resp.getLong("expires_in") - 300);
                return cachedToken;
            }
            log.error("[DingtalkSource] 获取 token 失败: {}", resp);
        } catch (Exception e) {
            log.error("[DingtalkSource] token 请求异常", e);
        }
        return null;
    }

    @Override
    public void fetchAll(SourceCallback callback) {
        log.info("[DingtalkSource] 全量拉取开始...");
        String token = getAccessToken();
        if (token == null) return;

        // 钉钉文档通常挂在群/部门空间下，按 unionId 拉取
        String cursor = "0";
        int total = 0;
        do {
            try {
                Map<String, Object> body = new HashMap<>();
                body.put("cursor", cursor);
                body.put("size", 100);

                JSONObject resp = restClient.post()
                    .uri(URI.create(DOC_LIST_URL + "?access_token=" + token))
                    .body(body)
                    .retrieve()
                    .body(JSONObject.class);

                if (resp == null || resp.getInteger("errcode") != 0) {
                    log.error("[DingtalkSource] 拉取失败: {}", resp);
                    break;
                }

                JSONObject result = resp.getJSONObject("result");
                JSONArray docs = result == null ? null : result.getJSONArray("docs");
                if (docs != null) {
                    for (int i = 0; i < docs.size(); i++) {
                        DocumentMeta meta = buildMeta(docs.getJSONObject(i));
                        if (meta != null) callback.onDocument(meta);
                        total++;
                    }
                }
                cursor = result == null ? "" : result.getString("next_cursor");
            } catch (Exception e) {
                log.error("[DingtalkSource] 全量拉取异常", e);
                break;
            }
        } while (cursor != null && !cursor.isEmpty() && !"0".equals(cursor));

        log.info("[DingtalkSource] 全量拉取完成 共 {} 篇", total);
    }

    @Override
    public void fetchIncremental(Instant since, SourceCallback callback) {
        log.info("[DingtalkSource] 增量拉取 since={}", since);
        fetchAll(callback); // MVP 简化
    }

    private DocumentMeta buildMeta(JSONObject doc) {
        try {
            String docId = doc.getString("doc_id");
            String title = doc.getString("title");
            Long updatedAt = doc.getLong("gmt_modified");
            if (updatedAt == null) updatedAt = doc.getLong("gmt_create");

            DocumentPermission perm = new DocumentPermission();
            perm.setDocId(Long.parseLong(docId));
            perm.setSource("dingtalk");
            perm.setSecurityLevel("internal");
            perm.setVisibleDeptIds(List.of());

            return new DocumentMeta(
                docId, sourceName(), title,
                "https://www.dingtalk.com/office/doc/" + docId,
                Instant.ofEpochSecond(updatedAt),
                perm, new byte[0], "text/markdown"
            );
        } catch (Exception e) {
            log.error("[DingtalkSource] 构建 meta 失败 doc={}", doc, e);
            return null;
        }
    }
}