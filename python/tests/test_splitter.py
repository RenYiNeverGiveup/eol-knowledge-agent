"""e2e 测试：结构感知切片器。"""
from __future__ import annotations

from eol_kb.splitter.text_splitter import StructureAwareTextSplitter


def test_markdown_split_by_headers():
    """Markdown 文档按标题切分。"""
    md = """# 标题一
内容一。

## 子标题一
详细内容一。

# 标题二
内容二。

## 子标题二
详细内容二。
"""
    splitter = StructureAwareTextSplitter(chunk_size=512, overlap=50)
    chunks = splitter.split(md)

    assert len(chunks) == 4
    assert chunks[0].startswith("# 标题一")
    assert chunks[2].startswith("# 标题二")


def test_plain_text_recursive_split():
    """普通文本递归切分（超过 chunk_size 时分块）。"""
    text = "。" * 100 + "。" * 100 + "。"
    splitter = StructureAwareTextSplitter(chunk_size=50, overlap=10)
    chunks = splitter.split(text)

    assert len(chunks) >= 2
    for c in chunks:
        assert len(c) <= 100  # 允许 overlap 累积


def test_empty_text():
    """空文本返回空列表。"""
    splitter = StructureAwareTextSplitter()
    assert splitter.split("") == []
    assert splitter.split("   \n\n  ") == []


def test_short_text_passthrough():
    """短文本不切分。"""
    text = "这是一段不超过 chunk_size 的文本。"
    splitter = StructureAwareTextSplitter(chunk_size=512)
    chunks = splitter.split(text)
    assert len(chunks) == 1
    assert chunks[0] == text
