"""图片 OCR 解析器（pytesseract，中文 chi_sim + 英文 eng）。"""
from __future__ import annotations

import io
import logging

from .document_parser import DocumentParser

logger = logging.getLogger(__name__)


class ImageParser(DocumentParser):
    """图片 OCR 解析器（依赖 tesseract-ocr + chi_sim 语言包）。"""

    MIME_TYPES = ("image/png", "image/jpeg", "image/jpg", "image/webp")

    def supports(self, mime_type: str) -> bool:
        return mime_type in self.MIME_TYPES

    def parse(self, content: bytes) -> str:
        try:
            from PIL import Image
            import pytesseract

            img = Image.open(io.BytesIO(content))
            text = pytesseract.image_to_string(img, lang="chi_sim+eng")
            return text.strip()
        except Exception as e:
            logger.error("[ImageParser] OCR 失败: %s", e)
            return ""
