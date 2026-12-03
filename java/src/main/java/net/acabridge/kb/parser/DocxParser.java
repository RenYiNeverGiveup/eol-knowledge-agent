package net.acabridge.kb.parser;

import lombok.extern.slf4j.Slf4j;
import org.apache.poi.xwpf.usermodel.XWPFDocument;
import org.apache.poi.xwpf.usermodel.XWPFParagraph;
import org.apache.poi.xwpf.usermodel.XWPFRun;
import org.apache.poi.xwpf.usermodel.XWPFTable;
import org.springframework.stereotype.Component;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.util.List;

/**
 * Word (.docx) 解析器（基于 Apache POI）
 *
 * <p>结构感知：
 * <ul>
 *   <li>标题（Heading 1-6）保留层级</li>
 *   <li>段落按原顺序输出</li>
 *   <li>表格以 Markdown 表格形式输出</li>
 *   <li>列表保留缩进</li>
 * </ul>
 */
@Slf4j
@Component
public class DocxParser implements DocumentParser {

    @Override
    public boolean supports(String mimeType) {
        return mimeType != null && (
            mimeType.contains("wordprocessingml") ||
            mimeType.contains("officedocument.wordprocessingml") ||
            mimeType.endsWith("docx")
        );
    }

    @Override
    public String parse(byte[] content) {
        if (content == null || content.length == 0) return "";
        try (XWPFDocument doc = new XWPFDocument(new ByteArrayInputStream(content))) {
            StringBuilder sb = new StringBuilder();

            // 段落
            for (XWPFParagraph para : doc.getParagraphs()) {
                String text = para.getText();
                if (text == null || text.trim().isEmpty()) continue;
                String style = para.getStyle();
                if (style != null && style.startsWith("Heading")) {
                    int level = extractHeadingLevel(style);
                    sb.append("#".repeat(Math.max(1, level))).append(" ").append(text).append("\n");
                } else if (para.getNumFmt() != null) {
                    sb.append("- ").append(text).append("\n");
                } else {
                    sb.append(text).append("\n");
                }
            }

            // 表格
            for (XWPFTable table : doc.getTables()) {
                sb.append(convertTable(table));
            }

            log.debug("[DocxParser] 解析完成 {} 字符", sb.length());
            return sb.toString();
        } catch (IOException e) {
            log.error("[DocxParser] 解析失败", e);
            return "";
        }
    }

    private int extractHeadingLevel(String style) {
        try {
            return Integer.parseInt(style.replace("Heading", "").trim());
        } catch (Exception e) {
            return 1;
        }
    }

    private String convertTable(XWPFTable table) {
        StringBuilder sb = new StringBuilder("\n");
        List<XWPFTable> rows = List.of(table);
        // POI 的 getRows() 返回表格行
        for (int i = 0; i < table.getNumberOfRows(); i++) {
            sb.append("|");
            table.getRow(i).getTableCells().forEach(cell -> {
                sb.append(" ").append(cell.getText().trim().replace("\n", " ")).append(" |");
            });
            sb.append("\n");
            if (i == 0) {
                sb.append("|").append(" --- |".repeat(table.getRow(0).getTableCells().size())).append("\n");
            }
        }
        return sb.toString();
    }
}