package net.acabridge.kb.parser;

import lombok.extern.slf4j.Slf4j;
import org.springframework.stereotype.Component;

/**
 * Markdown 解析器（轻量：直接透传 + 头部校验）
 *
 * <p>复杂 Markdown（含 Mermaid / LaTeX / HTML 嵌入）可考虑 commonmark-java。
 */
@Slf4j
@Component
public class MarkdownParser implements DocumentParser {

    @Override
    public boolean supports(String mimeType) {
        return mimeType != null && (
            mimeType.contains("markdown") || mimeType.contains("text/md") ||
            mimeType.endsWith("md") || mimeType.endsWith("markdown")
        );
    }

    @Override
    public String parse(byte[] content) {
        if (content == null || content.length == 0) return "";
        String md = new String(content, java.nio.charset.StandardCharsets.UTF_8);
        log.debug("[MarkdownParser] 解析完成 {} 字符", md.length());
        return md;
    }
}