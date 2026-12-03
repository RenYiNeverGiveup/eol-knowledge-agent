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

/**
 * SharePoint 文档源适配器（Microsoft Graph API）
 *
 * <p>API 文档：https://learn.microsoft.com/en-us/graph/api/resources/driveitem
 *
 * <p>认证：OAuth 2.0 Client Credentials（应用权限）
 * <p>权限：Files.Read.All / Sites.Read.All
 */
@Slf4j
@Component
public class SharePointSource implements DocumentSource {

    @Value("${kb.sharepoint.tenant-id:}")
    private String tenantId;

    @Value("${kb.sharepoint.client-id:}")
    private String clientId;

    @Value("${kb.sharepoint.client-secret:}")
    private String clientSecret;

    @Value("${kb.sharepoint.site-id:}")
    private String siteId;

    private final RestClient restClient = RestClient.builder().build();

    @Override
    public String sourceName() {
        return "sharepoint";
    }

    @Override
    public void fetchAll(SourceCallback callback) {
        log.info("[SharePointSource] 全量拉取开始...");
        if (clientId.isEmpty()) {
            log.warn("[SharePointSource] 未配置 client-id，跳过");
            return;
        }

        String token = getAccessToken();
        if (token == null) return;

        try {
            String url = String.format(
                "https://graph.microsoft.com/v1.0/sites/%s/drive/root/children",
                siteId);
            JSONObject resp = restClient.get()
                .uri(URI.create(url))
                .header("Authorization", "Bearer " + token)
                .retrieve()
                .body(JSONObject.class);

            if (resp == null) return;
            JSONArray items = resp.getJSONArray("value");
            if (items == null) return;

            int total = 0;
            for (int i = 0; i < items.size(); i++) {
                JSONObject item = items.getJSONObject(i);
                if (item.containsKey("file")) {
                    DocumentMeta meta = buildMeta(item);
                    if (meta != null) callback.onDocument(meta);
                    total++;
                }
            }
            log.info("[SharePointSource] 全量拉取完成 共 {} 篇", total);
        } catch (Exception e) {
            log.error("[SharePointSource] 全量拉取异常", e);
        }
    }

    @Override
    public void fetchIncremental(Instant since, SourceCallback callback) {
        log.info("[SharePointSource] 增量拉取 since={}", since);
        fetchAll(callback); // MVP 简化
    }

    /**
     * OAuth Client Credentials 流程
     */
    private String getAccessToken() {
        try {
            String url = String.format(
                "https://login.microsoftonline.com/%s/oauth2/v2.0/token", tenantId);
            Map<String, String> body = new HashMap<>();
            body.put("grant_type", "client_credentials");
            body.put("client_id", clientId);
            body.put("client_secret", clientSecret);
            body.put("scope", "https://graph.microsoft.com/.default");

            JSONObject resp = restClient.post()
                .uri(URI.create(url))
                .body(body)
                .retrieve()
                .body(JSONObject.class);

            return resp == null ? null : resp.getString("access_token");
        } catch (Exception e) {
            log.error("[SharePointSource] 获取 token 失败", e);
            return null;
        }
    }

    private DocumentMeta buildMeta(JSONObject item) {
        try {
            String docId = item.getString("id");
            String title = item.getString("name");
            String url = item.getString("webUrl");
            Long updatedAt = item.getLong("lastModifiedDateTime");

            DocumentPermission perm = new DocumentPermission();
            perm.setDocId(Long.parseLong(docId));
            perm.setSource("sharepoint");
            perm.setSecurityLevel("internal");
            perm.setVisibleDeptIds(List.of());

            // TODO: download via /drive/items/{id}/content
            return new DocumentMeta(
                docId, sourceName(), title, url,
                Instant.ofEpochSecond(updatedAt == null ? Instant.now().getEpochSecond() : updatedAt),
                perm, new byte[0], "application/octet-stream"
            );
        } catch (Exception e) {
            log.error("[SharePointSource] 构建 meta 失败 item={}", item, e);
            return null;
        }
    }
}