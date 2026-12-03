package net.acabridge.kb.sources;

import net.acabridge.kb.permission.DocumentPermission;

import java.time.Instant;
import java.util.Map;

/**
 * 文档源抽象（5 套实现：飞书 / 钉钉 / Confluence / SharePoint / 文件服务器）
 *
 * <p>Python 对照：python/src/eol_kb/sources/base.py
 */
public interface DocumentSource {

    /**
     * 文档元数据
     */
    record DocumentMeta(
        String docId,
        String source,
        String title,
        String url,
        Instant updatedAt,
        DocumentPermission permission,
        byte[] content,
        String mimeType
    ) {}

    /**
     * 源名称（feishu / dingtalk / confluence / sharepoint / file_server）
     */
    String sourceName();

    /**
     * 全量拉取（定时任务每天 02:00 调用）
     */
    void fetchAll(SourceCallback callback);

    /**
     * 增量拉取（基于上次同步时间戳）
     */
    void fetchIncremental(Instant since, SourceCallback callback);

    /**
     * 处理变更回调（写入 ES + Milvus）
     */
    @FunctionalInterface
    interface SourceCallback {
        void onDocument(DocumentMeta meta);
    }
}