"""PowerPoint .pptx 解析器（python-pptx）。"""
from __future__ import annotations

import io
import logging

from .document_parser import DocumentParser

logger = logging.getLogger(__name__)


class PptxParser(DocumentParser):
    """PPT 解析器，每张幻灯片转文字块（含备注）。"""

    MIME_TYPES = (
        "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        "application/vnd.ms-powerpoint",
    )

    def supports(self, mime_type: str) -> bool:
        return mime_type in self.MIME_TYPES

    def parse(self, content: bytes) -> str:
        try:
            from pptx import Presentation

            prs = Presentation(io.BytesIO(content))
            parts: list[str] = []
            for idx, slide in enumerate(prs.slides, 1):
                slide_parts: list[str] = []
                for shape in slide.shapes:
                    if shape.has_text_frame:
                        for para in shape.text_frame.paragraphs:
                            text = para.text.strip()
                            if text:
                                slide_parts.append(text)
                if slide_parts:
                    parts.append(f"# 第 {idx} 页\n" + "\n".join(slide_parts))

                # 备注
                if slide.has_notes_slide:
                    notes = slide.notes_slide.notes_text_frame.text.strip()
                    if notes:
                        parts.append(f"备注：{notes}")

            return "\n\n".join(parts)
        except Exception as e:
            logger.error("[PptxParser] 解析失败: %s", e)
            return ""
