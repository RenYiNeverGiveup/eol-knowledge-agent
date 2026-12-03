"""Markdown 解析器（透传 + 简单规范化）。"""
from __future__ import annotations

import logging

from .document_parser import DocumentParser

logger = logging.getLogger(__name__)


class MarkdownParser(DocumentParser):
    """Markdown 透传解析器（统一换行符 + 去 BOM）。"""

    MIME_TYPES = ("text/markdown", "text/x-markdown")

    def supports(self, mime_type: str) -> bool:
        return mime_type in self.MIME_TYPES

    def parse(self, content: bytes) -> str:
        try:
            text = content.decode("utf-8-sig")  # 去 BOM
            # 统一换行
            text = text.replace("\r\n", "\n").replace("\r", "\n")
            return text.strip()
        except UnicodeDecodeError:
            try:
                return content.decode("gbk").strip()
            except Exception as e:
                logger.error("[MarkdownParser] 解码失败: %s", e)
                return ""
