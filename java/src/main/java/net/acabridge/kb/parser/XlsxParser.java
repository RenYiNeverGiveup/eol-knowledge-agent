package net.acabridge.kb.parser;

import lombok.extern.slf4j.Slf4j;
import org.apache.poi.ss.usermodel.Cell;
import org.apache.poi.ss.usermodel.Row;
import org.apache.poi.ss.usermodel.Sheet;
import org.apache.poi.ss.usermodel.Workbook;
import org.apache.poi.xssf.usermodel.XSSFWorkbook;
import org.springframework.stereotype.Component;

import java.io.ByteArrayInputStream;
import java.io.IOException;

/**
 * Excel (.xlsx) 解析器（基于 Apache POI）
 *
 * <p>每个 Sheet 单独解析，第一行作为表头。
 * <p>输出格式：Sheet 名 + Markdown 表格。
 */
@Slf4j
@Component
public class XlsxParser implements DocumentParser {

    @Override
    public boolean supports(String mimeType) {
        return mimeType != null && (
            mimeType.contains("spreadsheetml") ||
            mimeType.contains("officedocument.spreadsheetml") ||
            mimeType.endsWith("xlsx") || mimeType.endsWith("xls")
        );
    }

    @Override
    public String parse(byte[] content) {
        if (content == null || content.length == 0) return "";
        try (Workbook workbook = new XSSFWorkbook(new ByteArrayInputStream(content))) {
            StringBuilder sb = new StringBuilder();
            for (int s = 0; s < workbook.getNumberOfSheets(); s++) {
                Sheet sheet = workbook.getSheetAt(s);
                sb.append("## Sheet: ").append(sheet.getSheetName()).append("\n\n");

                boolean firstRow = true;
                for (Row row : sheet) {
                    if (row.getPhysicalNumberOfCells() == 0) continue;
                    sb.append("|");
                    for (Cell cell : row) {
                        sb.append(" ").append(getCellValue(cell)).append(" |");
                    }
                    sb.append("\n");
                    if (firstRow) {
                        // 表头分隔行
                        int cols = row.getPhysicalNumberOfCells();
                        sb.append("|").append(" --- |".repeat(Math.max(1, cols))).append("\n");
                        firstRow = false;
                    }
                }
                sb.append("\n");
            }
            log.debug("[XlsxParser] 解析完成 {} 个 sheet", workbook.getNumberOfSheets());
            return sb.toString();
        } catch (IOException e) {
            log.error("[XlsxParser] 解析失败", e);
            return "";
        }
    }

    private String getCellValue(Cell cell) {
        if (cell == null) return "";
        return switch (cell.getCellType()) {
            case STRING -> cell.getStringCellValue();
            case NUMERIC -> String.valueOf(cell.getNumericCellValue());
            case BOOLEAN -> String.valueOf(cell.getBooleanCellValue());
            case FORMULA -> cell.getCellFormula();
            default -> "";
        };
    }
}