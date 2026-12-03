"""文档解析器接口与基础类（Python 端）。"""
from __future__ import annotations

from abc import ABC, abstractmethod


class DocumentParser(ABC):
    """文档解析器接口（与 Java 端 DocumentParser.java 对齐）。"""

    @abstractmethod
    def supports(self, mime_type: str) -> bool:
        """是否支持该 MIME 类型。"""

    @abstractmethod
    def parse(self, content: bytes) -> str:
        """解析文档字节流，返回纯文本/Markdown。"""
