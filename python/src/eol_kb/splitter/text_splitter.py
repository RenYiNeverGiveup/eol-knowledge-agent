"""结构感知文本切片器（Python 端，与 Java 端 StructureAwareTextSplitter.java 同构）。

策略：
- Markdown 文档：按 # / ## / ### 标题切分（保留章节完整）
- 普通文本：递归按段落 → 句子 → 字符切分（目标 512 / 重叠 50）
"""
from __future__ import annotations

import logging
import re
from typing import Any

logger = logging.getLogger(__name__)


class StructureAwareTextSplitter:
    """结构感知切片器（Markdown 标题 + 递归回退）。"""

    DEFAULT_CHUNK_SIZE = 512
    DEFAULT_OVERLAP = 50
    SEPARATORS = ["\n\n", "\n", "。", "！", "？", "；", ". ", "! ", "? ", "; ", " ", ""]

    def __init__(
        self,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
        overlap: int = DEFAULT_OVERLAP,
    ):
        self.chunk_size = chunk_size
        self.overlap = overlap

    def split(self, text: str) -> list[str]:
        """切分文本。"""
        if not text or not text.strip():
            return []

        # Markdown 标题优先
        if self._is_markdown(text):
            return self._split_markdown(text)
        return self._recursive_split(text, self.SEPARATORS)

    def _is_markdown(self, text: str) -> bool:
        """判断是否 Markdown（看前 1KB 内是否有标题/列表/链接语法）。"""
        sample = text[:1024]
        return bool(
            re.search(r"^#{1,6}\s+\S", sample, re.MULTILINE)
            or re.search(r"^[-*+]\s+\S", sample, re.MULTILINE)
            or re.search(r"^\d+\.\s+\S", sample, re.MULTILINE)
        )

    def _split_markdown(self, text: str) -> list[str]:
        """按 Markdown 标题切分（保留标题前缀）。"""
        lines = text.split("\n")
        sections: list[list[str]] = []
        current: list[str] = []
        for line in lines:
            if re.match(r"^#{1,6}\s+\S", line):
                if current:
                    sections.append(current)
                current = [line]
            else:
                current.append(line)
        if current:
            sections.append(current)

        # 每节过大则递归切
        chunks: list[str] = []
        for section in sections:
            section_text = "\n".join(section).strip()
            if not section_text:
                continue
            if len(section_text) <= self.chunk_size * 2:
                chunks.append(section_text)
            else:
                chunks.extend(self._recursive_split(section_text, self.SEPARATORS))
        return [c for c in chunks if c.strip()]

    def _recursive_split(self, text: str, separators: list[str]) -> list[str]:
        """递归回退切分。"""
        if len(text) <= self.chunk_size:
            return [text] if text.strip() else []

        # 选第一个能切的分隔符
        for idx, sep in enumerate(separators):
            if sep and sep in text:
                parts = text.split(sep)
                # 过滤空段
                parts = [p for p in parts if p]
                if not parts:
                    # 整段都是分隔符（如 "。。。"）→ 跳到下一级
                    continue
                merged = self._merge_parts(parts, sep)
                if not merged:
                    continue
                if all(len(p) <= self.chunk_size for p in merged):
                    next_seps = separators[idx + 1 :] or [""]
                    result: list[str] = []
                    for p in merged:
                        result.extend(self._recursive_split(p, next_seps))
                    return [r for r in result if r.strip()]
                return [m for m in merged if m.strip()]

        # 硬切（按 chunk_size）
        return [
            text[i : i + self.chunk_size]
            for i in range(0, len(text), self.chunk_size - self.overlap)
        ]

    def _merge_parts(self, parts: list[str], sep: str) -> list[str]:
        """合并小段，保留 overlap。"""
        chunks: list[str] = []
        buffer = ""
        for part in parts:
            if not part:
                continue
            candidate = (buffer + sep + part) if buffer else part
            if len(candidate) <= self.chunk_size:
                buffer = candidate
            else:
                if buffer:
                    chunks.append(buffer)
                if len(part) <= self.chunk_size:
                    buffer = part
                else:
                    # 单段超过 chunk_size → 硬切
                    for i in range(0, len(part), self.chunk_size - self.overlap):
                        chunks.append(part[i : i + self.chunk_size])
                    buffer = ""
        if buffer:
            chunks.append(buffer)
        return chunks
