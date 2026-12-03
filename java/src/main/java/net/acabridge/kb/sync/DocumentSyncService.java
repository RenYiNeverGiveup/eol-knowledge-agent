package net.acabridge.kb.sync;

import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import net.acabridge.kb.embedding.EmbeddingService;
import net.acabridge.kb.indexer.EsBm25Retriever;
import net.acabridge.kb.indexer.MilvusVectorStore;
import net.acabridge.kb.parser.DocumentParser;
import net.acabridge.kb.permission.DocumentPermission;
import net.acabridge.kb.sources.DocumentSource;
import net.acabridge.kb.splitter.StructureAwareTextSplitter;
import org.springframework.scheduling.annotation.Scheduled;
import org.springframework.stereotype.Service;

import java.time.Instant;
import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * 文档同步服务
 *
 * <p>职责：每天 02:00 全量同步 + 接收 Webhook 增量同步
 *
 * <p>流程：
 * <ol>
 *   <li>DocumentSource.fetchAll 拉取文档</li>
 *   <li>DocumentParser 解析（PDF/Word/Excel/PPT/图片/MD）</li>
 *   <li>StructureAwareTextSplitter 结构感知切片</li>
 *   <li>EmbeddingService 计算向量（带缓存）</li>
 *   <li>MilvusVectorStore 写入向量</li>
 *   <li>EsBm25Retriever 写入倒排索引</li>
 * </ol>
 */
@Slf4j
@Service
@RequiredArgsConstructor
public class DocumentSyncService {

    private final List<DocumentSource> documentSources;
    private final List<DocumentParser> parsers;
    private final StructureAwareTextSplitter splitter;
    private final EmbeddingService embeddingService;
    private final MilvusVectorStore milvusStore;
    private final EsBm25Retriever bm25Indexer;

    /**
     * 每天凌晨 2 点全量同步
     */
    @Scheduled(cron = "0 0 2 * * ?")
    public void fullSyncAll() {
        log.info("[DocumentSyncService] ===== 开始全量同步 =====");
        for (DocumentSource source : documentSources) {
            try {
                source.fetchAll(this::ingestDocument);
            } catch (Exception e) {
                log.error("[DocumentSyncService] {} 全量同步失败", source.sourceName(), e);
            }
        }
        log.info("[DocumentSyncService] ===== 全量同步完成 =====");
    }

    /**
     * 增量同步入口（Webhook 回调调用）
     */
    public void incrementalSync(String sourceName, Instant since) {
        log.info("[DocumentSyncService] 增量同步 source={} since={}", sourceName, since);
        for (DocumentSource source : documentSources) {
            if (!source.sourceName().equals(sourceName)) continue;
            try {
                source.fetchIncremental(since, this::ingestDocument);
            } catch (Exception e) {
                log.error("[DocumentSyncService] {} 增量同步失败", sourceName, e);
            }
        }
    }

    /**
     * 处理单个文档：解析 → 切片 → Embedding → 写入 ES + Milvus
     */
    public void ingestDocument(DocumentSource.DocumentMeta meta) {
        long start = System.currentTimeMillis();
        try {
            String text = parseContent(meta);
            if (text.isBlank()) {
                log.warn("[DocumentSyncService] 文档解析为空 docId={}", meta.docId());
                return;
            }

            // 切片
            List<String> chunks = splitter.split(text);
            log.debug("[DocumentSyncService] docId={} 切分为 {} 块", meta.docId(), chunks.size());

            DocumentPermission perm = meta.permission();

            // 逐块 Embedding + 写入
            for (int i = 0; i < chunks.size(); i++) {
                String chunk = chunks.get(i);
                List<Float> embedding = embeddingService.embed(chunk);

                Long chunkId = Long.parseLong(meta.docId()) * 1000L + i;
                milvusStore.insert(chunkId, chunk, embedding,
                    perm.getVisibleDeptIds(), perm.getSecurityLevel());

                // 写 ES 倒排索引（每块一行）
                Map<String, Object> esDoc = new HashMap<>();
                esDoc.put("docId", chunkId);
                esDoc.put("title", meta.title());
                esDoc.put("content", chunk);
                esDoc.put("visibleDeptIds", perm.getVisibleDeptIds());
                esDoc.put("securityLevel", perm.getSecurityLevel());
                esDoc.put("requiredPerms", perm.getRequiredPerms());
                esDoc.put("source", meta.source());
                esDoc.put("url", meta.url());
                bm25Indexer.indexDocument(esDoc);
            }

            log.info("[DocumentSyncService] 索引完成 docId={} chunks={} cost={}ms",
                meta.docId(), chunks.size(), System.currentTimeMillis() - start);
        } catch (Exception e) {
            log.error("[DocumentSyncService] 处理文档失败 docId={}", meta.docId(), e);
        }
    }

    /**
     * 选合适的 Parser
     */
    private String parseContent(DocumentSource.DocumentMeta meta) {
        if (meta.content() == null || meta.content().length == 0) {
            return "";
        }
        for (DocumentParser parser : parsers) {
            if (parser.supports(meta.mimeType())) {
                return parser.parse(meta.content());
            }
        }
        log.warn("[DocumentSyncService] 无可用 parser mimeType={}", meta.mimeType());
        return "";
    }
}