"""Word .docx 解析器（python-docx）。"""
from __future__ import annotations

import io
import logging

from .document_parser import DocumentParser

logger = logging.getLogger(__name__)


class DocxParser(DocumentParser):
    """Word 2007+ 文档解析器（保留段落 + 表格结构）。"""

    MIME_TYPES = (
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        "application/msword",
    )

    def supports(self, mime_type: str) -> bool:
        return mime_type in self.MIME_TYPES

    def parse(self, content: bytes) -> str:
        try:
            from docx import Document

            doc = Document(io.BytesIO(content))
            parts: list[str] = []

            # 段落
            for para in doc.paragraphs:
                text = para.text.strip()
                if text:
                    parts.append(text)

            # 表格
            for table in doc.tables:
                for row in table.rows:
                    cells = [cell.text.strip() for cell in row.cells]
                    parts.append(" | ".join(cells))

            return "\n\n".join(parts)
        except Exception as e:
            logger.error("[DocxParser] 解析失败: %s", e)
            return ""
