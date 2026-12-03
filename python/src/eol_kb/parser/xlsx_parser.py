"""Excel .xlsx 解析器（openpyxl，输出 Markdown 表格）。"""
from __future__ import annotations

import io
import logging

from .document_parser import DocumentParser

logger = logging.getLogger(__name__)


class XlsxParser(DocumentParser):
    """Excel 解析器，每个 sheet 转 Markdown 表格。"""

    MIME_TYPES = (
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        "application/vnd.ms-excel",
    )

    def supports(self, mime_type: str) -> bool:
        return mime_type in self.MIME_TYPES

    def parse(self, content: bytes) -> str:
        try:
            from openpyxl import load_workbook

            wb = load_workbook(io.BytesIO(content), data_only=True, read_only=True)
            parts: list[str] = []
            for sheet_name in wb.sheetnames:
                ws = wb[sheet_name]
                parts.append(f"# {sheet_name}\n")

                rows: list[list[str]] = []
                for row in ws.iter_rows(values_only=True):
                    rows.append([str(c) if c is not None else "" for c in row])
                if not rows:
                    continue

                # Markdown 表格
                header = rows[0]
                parts.append("| " + " | ".join(header) + " |")
                parts.append("| " + " | ".join(["---"] * len(header)) + " |")
                for row in rows[1:]:
                    parts.append("| " + " | ".join(row) + " |")
                parts.append("")  # 空行

            wb.close()
            return "\n".join(parts)
        except Exception as e:
            logger.error("[XlsxParser] 解析失败: %s", e)
            return ""
