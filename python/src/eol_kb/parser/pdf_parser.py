"""PDF 解析器（PyMuPDF / pdfplumber 双实现）。"""
from __future__ import annotations

import logging

from .document_parser import DocumentParser

logger = logging.getLogger(__name__)


class PdfParser(DocumentParser):
    """PDF 文档解析器（默认用 PyMuPDF，速度快；fallback pdfplumber 处理扫描件）。"""

    MIME_TYPES = ("application/pdf",)

    def supports(self, mime_type: str) -> bool:
        return mime_type in self.MIME_TYPES

    def parse(self, content: bytes) -> str:
        try:
            import fitz  # PyMuPDF

            doc = fitz.open(stream=content, filetype="pdf")
            parts: list[str] = []
            for page in doc:
                parts.append(page.get_text())
            doc.close()
            return "\n\n".join(parts).strip()
        except Exception as e:
            logger.warning("[PdfParser] PyMuPDF 失败，尝试 pdfplumber: %s", e)
            try:
                import pdfplumber

                import io

                with pdfplumber.open(io.BytesIO(content)) as pdf:
                    return "\n\n".join((p.extract_text() or "") for p in pdf.pages).strip()
            except Exception as e2:
                logger.error("[PdfParser] pdfplumber 也失败: %s", e2)
                return ""
