package net.acabridge.kb.parser;

import lombok.extern.slf4j.Slf4j;
import org.apache.pdfbox.Loader;
import org.apache.pdfbox.pdmodel.PDDocument;
import org.apache.pdfbox.text.PDFTextStripper;
import org.springframework.stereotype.Component;

import java.io.IOException;

/**
 * PDF 解析器（基于 Apache PDFBox 3.x）
 *
 * <p>支持中英文 PDF、表格识别（基础）、页面结构保留。
 * <p>复杂场景（扫描件 PDF）建议走 OCR + Vision 模型（参考 aca-data-service）。
 */
@Slf4j
@Component
public class PdfParser implements DocumentParser {

    @Override
    public boolean supports(String mimeType) {
        return "application/pdf".equalsIgnoreCase(mimeType)
            || mimeType != null && mimeType.toLowerCase().endsWith("pdf");
    }

    @Override
    public String parse(byte[] content) {
        if (content == null || content.length == 0) return "";
        try (PDDocument document = Loader.loadPDF(content)) {
            PDFTextStripper stripper = new PDFTextStripper();
            // 保持页面顺序（按页号标注）
            stripper.setSortByPosition(true);
            StringBuilder sb = new StringBuilder();
            int totalPages = document.getNumberOfPages();
            for (int i = 1; i <= totalPages; i++) {
                stripper.setStartPage(i);
                stripper.setEndPage(i);
                String pageText = stripper.getText(document);
                if (!pageText.trim().isEmpty()) {
                    sb.append("=== Page ").append(i).append(" ===\n");
                    sb.append(pageText).append("\n");
                }
            }
            log.debug("[PdfParser] 解析完成 {} 页 {} 字符", totalPages, sb.length());
            return sb.toString();
        } catch (IOException e) {
            log.error("[PdfParser] 解析失败", e);
            return "";
        }
    }
}