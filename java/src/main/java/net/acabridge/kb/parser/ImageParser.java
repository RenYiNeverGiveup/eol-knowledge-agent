package net.acabridge.kb.parser;

import lombok.extern.slf4j.Slf4j;
import net.sourceforge.tess4j.Tesseract;
import org.springframework.stereotype.Component;

import java.io.ByteArrayInputStream;
import java.io.InputStream;

/**
 * 图片 OCR 解析器（基于 Tesseract）
 *
 * <p>支持 JPG/PNG/BMP/TIFF。
 * <p>复杂场景（公式 / 图表 / 手写）建议用 Qwen-VL / Doubao-Vision 多模态模型。
 */
@Slf4j
@Component
public class ImageParser implements DocumentParser {

    private final Tesseract tesseract;

    public ImageParser() {
        tesseract = new Tesseract();
        tesseract.setLanguage("chi_sim+eng");
        tesseract.setDatapath("/opt/tesseract-data");
    }

    @Override
    public boolean supports(String mimeType) {
        return mimeType != null && (
            mimeType.startsWith("image/") ||
            mimeType.endsWith("jpg") || mimeType.endsWith("png") ||
            mimeType.endsWith("jpeg") || mimeType.endsWith("bmp") ||
            mimeType.endsWith("tiff")
        );
    }

    @Override
    public String parse(byte[] content) {
        if (content == null || content.length == 0) return "";
        try (InputStream is = new ByteArrayInputStream(content)) {
            // Tesseract 接受 BufferedImage，先转一次
            java.awt.image.BufferedImage image = javax.imageio.ImageIO.read(is);
            if (image == null) return "";
            String result = tesseract.doOCR(image);
            log.debug("[ImageParser] OCR 完成 {} 字符", result.length());
            return result;
        } catch (Exception e) {
            log.error("[ImageParser] OCR 失败", e);
            return "";
        }
    }
}