package net.acabridge.kb.parser;

import lombok.extern.slf4j.Slf4j;
import org.apache.poi.xslf.usermodel.XMLSlideShow;
import org.apache.poi.xslf.usermodel.XSLFSlide;
import org.apache.poi.xslf.usermodel.XSLFTextShape;
import org.springframework.stereotype.Component;

import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.util.List;

/**
 * PowerPoint (.pptx) 解析器（基于 Apache POI）
 *
 * <p>每页幻灯片独立解析，输出格式：=== Slide N === + 文本块。
 */
@Slf4j
@Component
public class PptxParser implements DocumentParser {

    @Override
    public boolean supports(String mimeType) {
        return mimeType != null && (
            mimeType.contains("presentationml") ||
            mimeType.contains("officedocument.presentationml") ||
            mimeType.endsWith("pptx") || mimeType.endsWith("ppt")
        );
    }

    @Override
    public String parse(byte[] content) {
        if (content == null || content.length == 0) return "";
        try (XMLSlideShow ppt = new XMLSlideShow(new ByteArrayInputStream(content))) {
            StringBuilder sb = new StringBuilder();
            List<XSLFSlide> slides = ppt.getSlides();
            for (int i = 0; i < slides.size(); i++) {
                XSLFSlide slide = slides.get(i);
                sb.append("=== Slide ").append(i + 1).append(" ===\n");
                for (org.apache.poi.xslf.usermodel.XSLFShape shape : slide.getShapes()) {
                    if (shape instanceof XSLFTextShape textShape) {
                        String text = textShape.getText();
                        if (text != null && !text.trim().isEmpty()) {
                            sb.append(text).append("\n");
                        }
                    }
                }
                sb.append("\n");
            }
            log.debug("[PptxParser] 解析完成 {} 页", slides.size());
            return sb.toString();
        } catch (IOException e) {
            log.error("[PptxParser] 解析失败", e);
            return "";
        }
    }
}