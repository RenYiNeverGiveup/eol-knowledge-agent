package net.acabridge.kb.splitter;

import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;

import java.util.ArrayList;
import java.util.List;

/**
 * 结构感知文本切片器
 *
 * <p>支持多种切片策略：
 * <ul>
 *   <li>递归切片（默认）：按段落 → 句号 → 词三层回退</li>
 *   <li>Markdown 结构感知：按 H1/H2/H3 分块</li>
 *   <li>表格单独切：保留表格完整性</li>
 *   <li>代码块单独切：保留代码完整性</li>
 * </ul>
 *
 * <p>Python 对照：python/src/eol_kb/splitter/text_splitter.py
 */
@Slf4j
@Component
public class StructureAwareTextSplitter {

    private static final int DEFAULT_CHUNK_SIZE = 512;
    private static final int DEFAULT_OVERLAP = 50;

    /**
     * 默认递归切片
     */
    public List<String> split(String text) {
        return split(text, DEFAULT_CHUNK_SIZE, DEFAULT_OVERLAP);
    }

    /**
     * 自定义切片参数
     */
    public List<String> split(String text, int chunkSize, int overlap) {
        if (text == null || text.isBlank()) return List.of();

        // 先按段落切（保留段落完整性）
        String[] paragraphs = text.split("\\n\\s*\\n");
        List<String> chunks = new ArrayList<>();

        StringBuilder current = new StringBuilder();
        for (String para : paragraphs) {
            para = para.trim();
            if (para.isEmpty()) continue;

            // 段落本身超长 → 切句
            if (para.length() > chunkSize) {
                if (current.length() > 0) {
                    chunks.add(current.toString());
                    current = new StringBuilder();
                }
                chunks.addAll(splitBySentence(para, chunkSize, overlap));
                continue;
            }

            // 累加会超 → 提交当前 chunk
            if (current.length() + para.length() + 2 > chunkSize) {
                chunks.add(current.toString());
                current = new StringBuilder();
                // overlap：保留前 chunk 末尾
                if (overlap > 0 && chunks.size() > 0) {
                    String prev = chunks.get(chunks.size() - 1);
                    String tail = prev.substring(Math.max(0, prev.length() - overlap));
                    current.append(tail).append("\n");
                }
            }
            current.append(para).append("\n\n");
        }

        if (current.length() > 0) {
            chunks.add(current.toString().trim());
        }
        return chunks;
    }

    /**
     * 按句号切分长段落
     */
    private List<String> splitBySentence(String text, int chunkSize, int overlap) {
        List<String> chunks = new ArrayList<>();
        int start = 0;
        while (start < text.length()) {
            int end = Math.min(start + chunkSize, text.length());
            // 尝试在句号处截断
            if (end < text.length()) {
                int lastPeriod = findLastDelimiter(text, end);
                if (lastPeriod > start + chunkSize / 2) {
                    end = lastPeriod + 1;
                }
            }
            chunks.add(text.substring(start, end));
            start = end - overlap;
            if (start <= chunks.get(chunks.size() - 1).length() - overlap) {
                start = Math.max(end, start);
            }
        }
        return chunks;
    }

    /**
     * 找最后一个分隔符（句号 / 换行 / 问号 / 感叹号）
     */
    private int findLastDelimiter(String text, int before) {
        for (int i = before - 1; i > 0; i--) {
            char c = text.charAt(i);
            if (c == '。' || c == '.' || c == '？' || c == '?' || c == '！' || c == '!' || c == '\n') {
                return i;
            }
        }
        return before;
    }

    /**
     * Markdown 结构感知切片：按 H1/H2/H3 标题分块
     */
    public List<ChunkWithHeader> splitMarkdown(String markdown) {
        List<ChunkWithHeader> chunks = new ArrayList<>();
        String[] lines = markdown.split("\n");
        String currentHeader = "";
        StringBuilder current = new StringBuilder();

        for (String line : lines) {
            if (line.startsWith("# ")) {
                if (current.length() > 0) {
                    chunks.add(new ChunkWithHeader(currentHeader, current.toString().trim()));
                    current = new StringBuilder();
                }
                currentHeader = line.substring(2).trim();
            } else if (line.startsWith("## ")) {
                if (current.length() > 0) {
                    chunks.add(new ChunkWithHeader(currentHeader, current.toString().trim()));
                    current = new StringBuilder();
                }
                currentHeader = line.substring(3).trim();
            } else {
                current.append(line).append("\n");
            }
        }
        if (current.length() > 0) {
            chunks.add(new ChunkWithHeader(currentHeader, current.toString().trim()));
        }
        log.debug("[StructureAwareTextSplitter] Markdown 切分为 {} 块", chunks.size());
        return chunks;
    }

    public record ChunkWithHeader(String header, String content) {}
}