package net.acabridge.kb.parser;

/**
 * 文档解析抽象（PDF / Word / Excel / PPT / 图片 / Markdown）
 *
 * <p>Python 对照：python/src/eol_kb/parser/base.py
 */
public interface DocumentParser {

    /**
     * 是否支持该 MIME 类型
     */
    boolean supports(String mimeType);

    /**
     * 解析文档为纯文本（含结构信息）
     */
    String parse(byte[] content);
}