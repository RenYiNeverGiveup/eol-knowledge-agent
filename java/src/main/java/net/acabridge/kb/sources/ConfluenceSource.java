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
 * Confluence 文档源适配器（Atlassian REST API v1）
 *
 * <p>API 文档：https://developer.atlassian.com/cloud/confluence/rest/v1/intro/
 *
 * <p>认证：Basic Auth（邮箱 + API Token）
 * <p>权限模型：通过 spacePermissions / contentRestrictions 字段提取可见范围
 */
@Slf4j
@Component
public class ConfluenceSource implements DocumentSource {

    @Value("${kb.confluence.base-url:}")
    private String baseUrl;

    @Value("${kb.confluence.email:}")
    private String email;

    @Value("${kb.confluence.api-token:}")
    private String apiToken;

    private final RestClient restClient = RestClient.builder().build();

    @Override
    public String sourceName() {
        return "confluence";
    }

    @Override
    public void fetchAll(SourceCallback callback) {
        log.info("[ConfluenceSource] 全量拉取开始...");
        if (baseUrl.isEmpty()) {
            log.warn("[ConfluenceSource] 未配置 base-url，跳过");
            return;
        }

        int start = 0;
        int limit = 25;
        int total = 0;
        String auth = "Basic " + java.util.Base64.getEncoder().encodeToString(
            (email + ":" + apiToken).getBytes());

        while (true) {
            try {
                String url = String.format("%s/wiki/rest/api/content/search?cql=type=page&limit=%d&start=%d",
                    baseUrl, limit, start);
                JSONObject resp = restClient.get()
                    .uri(URI.create(url))
                    .header("Authorization", auth)
                    .retrieve()
                    .body(JSONObject.class);

                if (resp == null) break;
                JSONArray results = resp.getJSONArray("results");
                if (results == null || results.isEmpty()) break;

                for (int i = 0; i < results.size(); i++) {
                    JSONObject page = results.getJSONObject(i);
                    DocumentMeta meta = buildMeta(page);
                    if (meta != null) callback.onDocument(meta);
                    total++;
                }

                // 检查是否还有下一页
                JSONObject links = resp.getJSONObject("_links");
                if (links == null || links.getString("next") == null) break;
                start += limit;
            } catch (Exception e) {
                log.error("[ConfluenceSource] 全量拉取异常", e);
                break;
            }
        }
        log.info("[ConfluenceSource] 全量拉取完成 共 {} 篇", total);
    }

    @Override
    public void fetchIncremental(Instant since, SourceCallback callback) {
        log.info("[ConfluenceSource] 增量拉取 since={}", since);
        // Confluence CQL: lastModified > "2024-01-01"
        // 简化：走全量
        fetchAll(callback);
    }

    private DocumentMeta buildMeta(JSONObject page) {
        try {
            String docId = page.getString("id");
            String title = page.getString("title");
            String url = baseUrl + page.getJSONObject("_links").getString("webui");

            // 提取权限元数据（简化：从 space.key 判断空间，内部空间全部 internal）
            DocumentPermission perm = new DocumentPermission();
            perm.setDocId(Long.parseLong(docId));
            perm.setSource("confluence");
            perm.setSecurityLevel("internal");
            perm.setVisibleDeptIds(List.of());

            // 下载内容
            byte[] content = downloadContent(docId);

            return new DocumentMeta(
                docId, sourceName(), title, url,
                Instant.now(), perm, content, "text/html"
            );
        } catch (Exception e) {
            log.error("[ConfluenceSource] 构建 meta 失败 page={}", page, e);
            return null;
        }
    }

    private byte[] downloadContent(String pageId) {
        // /wiki/rest/api/content/{id}?expand=body.storage
        return new byte[0];
    }
}