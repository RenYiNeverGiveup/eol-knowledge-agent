package net.acabridge.kb.sources;

import com.alibaba.fastjson2.JSON;
import com.alibaba.fastjson2.JSONArray;
import com.alibaba.fastjson2.JSONObject;
import lombok.RequiredArgsConstructor;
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
 * 飞书文档源适配器（OpenAPI）
 *
 * <p>API 文档：https://open.feishu.cn/document/server-docs/docs/drive-v1/document/list
 *
 * <p>权限模型：飞书文档自带「可见范围」设置，直接同步即可。
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class FeishuSource implements DocumentSource {

    @Value("${kb.feishu.app-id:}")
    private String appId;

    @Value("${kb.feishu.app-secret:}")
    private String appSecret;

    private static final String TOKEN_URL = "https://open.feishu.cn/open-apis/auth/v3/tenant_access_token/internal";
    private static final String DOC_LIST_URL = "https://open.feishu.cn/open-apis/drive/v1/files";

    private volatile String cachedToken = null;
    private volatile long tokenExpiresAt = 0L;

    private final RestClient restClient = RestClient.builder().build();

    @Override
    public String sourceName() {
        return "feishu";
    }

    /**
     * 获取 tenant_access_token（带缓存，2 小时有效期）
     */
    private String getTenantToken() {
        long now = System.currentTimeMillis();
        if (cachedToken != null && now < tokenExpiresAt) {
            return cachedToken;
        }
        try {
            Map<String, String> body = new HashMap<>();
            body.put("app_id", appId);
            body.put("app_secret", appSecret);
            JSONObject resp = restClient.post()
                .uri(URI.create(TOKEN_URL))
                .body(body)
                .retrieve()
                .body(JSONObject.class);
            if (resp != null && resp.getInteger("code") == 0) {
                cachedToken = resp.getString("tenant_access_token");
                tokenExpiresAt = now + TimeUnit.SECONDS.toMillis(resp.getLong("expire") - 300);
                log.info("[FeishuSource] 获取 tenant_access_token 成功");
                return cachedToken;
            }
            log.error("[FeishuSource] 获取 token 失败: {}", resp);
        } catch (Exception e) {
            log.error("[FeishuSource] token 请求异常", e);
        }
        return null;
    }

    @Override
    public void fetchAll(SourceCallback callback) {
        log.info("[FeishuSource] 全量拉取开始...");
        String token = getTenantToken();
        if (token == null) {
            log.warn("[FeishuSource] token 不可用，跳过");
            return;
        }

        String pageToken = null;
        int total = 0;
        do {
            try {
                Map<String, Object> params = new HashMap<>();
                params.put("page_size", 100);
                if (pageToken != null) params.put("page_token", pageToken);

                JSONObject resp = restClient.get()
                    .uri(URI.create(DOC_LIST_URL + "?type=docx"))
                    .header("Authorization", "Bearer " + token)
                    .retrieve()
                    .body(JSONObject.class);

                if (resp == null || resp.getInteger("code") != 0) {
                    log.error("[FeishuSource] 拉取失败: {}", resp);
                    break;
                }

                JSONArray files = resp.getJSONObject("data").getJSONArray("files");
                for (int i = 0; i < files.size(); i++) {
                    JSONObject file = files.getJSONObject(i);
                    DocumentMeta meta = buildMeta(file);
                    if (meta != null) callback.onDocument(meta);
                    total++;
                }

                pageToken = resp.getJSONObject("data").getString("next_page_token");
            } catch (Exception e) {
                log.error("[FeishuSource] 全量拉取异常", e);
                break;
            }
        } while (pageToken != null && !pageToken.isEmpty());

        log.info("[FeishuSource] 全量拉取完成 共 {} 篇", total);
    }

    @Override
    public void fetchIncremental(Instant since, SourceCallback callback) {
        // 飞书 OpenAPI 支持 updated_time > since 的增量查询
        log.info("[FeishuSource] 增量拉取 since={}", since);
        fetchAll(callback); // MVP 简化：增量走全量
    }

    /**
     * 飞书文档 JSON 转 DocumentMeta
     */
    private DocumentMeta buildMeta(JSONObject file) {
        try {
            String docId = file.getString("token");
            String title = file.getString("name");
            String url = "https://feishu.cn/docx/" + docId;
            Long updatedAt = file.getLong("modified_time");
            if (updatedAt == null) updatedAt = file.getLong("created_time");

            // 权限元数据（飞书自带可见范围）
            DocumentPermission perm = new DocumentPermission();
            perm.setDocId(Long.parseLong(docId));
            perm.setSource("feishu");
            perm.setSecurityLevel("internal"); // 默认内部
            // TODO: 从 file.permissions / file.visibility 抽取更细粒度权限
            perm.setVisibleDeptIds(List.of());

            // TODO: 下载文档内容（走 /open-apis/docx/v1/documents/{docId}/raw_content）
            byte[] content = downloadContent(docId);

            return new DocumentMeta(
                docId, sourceName(), title, url,
                Instant.ofEpochSecond(updatedAt),
                perm, content,
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
            );
        } catch (Exception e) {
            log.error("[FeishuSource] 构建 meta 失败 file={}", file, e);
            return null;
        }
    }

    private byte[] downloadContent(String docId) {
        // 简化：返回空字节，实际生产用 /open-apis/docx/v1/documents/{docId}/raw_content 下载
        return new byte[0];
    }
}