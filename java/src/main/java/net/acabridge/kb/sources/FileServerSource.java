package net.acabridge.kb.sources;

import lombok.extern.slf4j.Slf4j;
import net.acabridge.kb.permission.DocumentPermission;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.stereotype.Component;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.nio.file.attribute.BasicFileAttributes;
import java.time.Instant;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.Stream;

/**
 * 文件服务器文档源适配器（本地文件 / NFS / SMB 挂载）
 *
 * <p>扫描指定根目录下所有文档（递归），权限元数据从目录结构推断：
 * <ul>
 *   <li><code>/confidential/</code> 目录下的文档：confidential</li>
 *   <li><code>/public/</code> 目录下的文档：public</li>
 *   <li>其他：internal（默认所有登录用户可见）</li>
 * </ul>
 */
@Slf4j
@Component
public class FileServerSource implements DocumentSource {

    @Value("${kb.file-server.root-path:/data/kb-docs}")
    private String rootPath;

    @Value("${kb.file-server.dept-mapping:}")
    private String deptMapping; // 路径前缀 → 部门 ID 映射 JSON

    private Map<String, Long> pathToDeptMap = new HashMap<>();

    @Override
    public String sourceName() {
        return "file_server";
    }

    @Override
    public void fetchAll(SourceCallback callback) {
        log.info("[FileServerSource] 全量扫描 root={}", rootPath);
        Path root = Paths.get(rootPath);
        if (!Files.isDirectory(root)) {
            log.warn("[FileServerSource] 根目录不存在: {}", rootPath);
            return;
        }

        int[] total = {0};
        try (Stream<Path> stream = Files.walk(root)) {
            stream.filter(Files::isRegularFile)
                .filter(this::isSupportedFile)
                .forEach(path -> {
                    DocumentMeta meta = buildMeta(root, path);
                    if (meta != null) callback.onDocument(meta);
                    total[0]++;
                });
        } catch (IOException e) {
            log.error("[FileServerSource] 扫描失败", e);
        }
        log.info("[FileServerSource] 全量扫描完成 共 {} 篇", total[0]);
    }

    @Override
    public void fetchIncremental(Instant since, SourceCallback callback) {
        log.info("[FileServerSource] 增量扫描 since={}", since);
        Path root = Paths.get(rootPath);
        if (!Files.isDirectory(root)) return;

        try (Stream<Path> stream = Files.walk(root)) {
            stream.filter(Files::isRegularFile)
                .filter(this::isSupportedFile)
                .forEach(path -> {
                    try {
                        BasicFileAttributes attr = Files.readAttributes(path, BasicFileAttributes.class);
                        Instant modified = attr.lastModifiedTime().toInstant();
                        if (modified.isAfter(since)) {
                            DocumentMeta meta = buildMeta(root, path);
                            if (meta != null) callback.onDocument(meta);
                        }
                    } catch (IOException e) {
                        log.error("[FileServerSource] 读取属性失败 path={}", path, e);
                    }
                });
        } catch (IOException e) {
            log.error("[FileServerSource] 增量扫描失败", e);
        }
    }

    private boolean isSupportedFile(Path path) {
        String name = path.toString().toLowerCase();
        return name.endsWith(".pdf") || name.endsWith(".docx") || name.endsWith(".xlsx")
            || name.endsWith(".pptx") || name.endsWith(".md") || name.endsWith(".txt")
            || name.endsWith(".png") || name.endsWith(".jpg");
    }

    private DocumentMeta buildMeta(Path root, Path path) {
        try {
            String relative = root.relativize(path).toString();
            String docId = String.valueOf(path.toAbsolutePath().hashCode());
            String title = path.getFileName().toString();
            Instant modified = Files.getLastModifiedTime(path).toInstant();
            byte[] content = Files.readAllBytes(path);

            // 从路径推断权限
            DocumentPermission perm = new DocumentPermission();
            perm.setDocId(Long.parseLong(docId));
            perm.setSource(sourceName());

            String securityLevel = "internal";
            if (relative.contains("/confidential/") || relative.startsWith("confidential/")) {
                securityLevel = "confidential";
            } else if (relative.contains("/public/") || relative.startsWith("public/")) {
                securityLevel = "public";
            }
            perm.setSecurityLevel(securityLevel);
            perm.setVisibleDeptIds(List.of());

            String mime = guessMime(path.toString());
            return new DocumentMeta(
                docId, sourceName(), title, path.toUri().toString(),
                modified, perm, content, mime
            );
        } catch (IOException e) {
            log.error("[FileServerSource] 构建 meta 失败 path={}", path, e);
            return null;
        }
    }

    private String guessMime(String filename) {
        String lower = filename.toLowerCase();
        if (lower.endsWith(".pdf")) return "application/pdf";
        if (lower.endsWith(".docx")) return "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
        if (lower.endsWith(".xlsx")) return "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
        if (lower.endsWith(".pptx")) return "application/vnd.openxmlformats-officedocument.presentationml.presentation";
        if (lower.endsWith(".md")) return "text/markdown";
        if (lower.endsWith(".png")) return "image/png";
        if (lower.endsWith(".jpg")) return "image/jpeg";
        return "text/plain";
    }
}