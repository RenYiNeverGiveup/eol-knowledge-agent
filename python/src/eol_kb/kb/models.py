"""知识库（KB）Pydantic 数据模型。

★ v4 新增：完整多 KB 系统的请求/响应结构。
"""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class KbInfo(BaseModel):
    """知识库信息。"""

    kb_id: str = Field(..., description="知识库 ID（短 UUID 形式，如 'kb_a1b2c3'）")
    name: str = Field(..., description="知识库显示名")
    description: str = Field(default="", description="描述")
    doc_count: int = Field(default=0, description="文档数")
    chunk_count: int = Field(default=0, description="切片总数")
    created_at: datetime = Field(default_factory=datetime.now)
    updated_at: datetime = Field(default_factory=datetime.now)


class KbCreateRequest(BaseModel):
    """创建 KB 请求。"""

    name: str = Field(..., min_length=1, max_length=64, description="KB 名称")
    description: str = Field(default="", max_length=500, description="KB 描述")


class DocumentInfo(BaseModel):
    """文档信息。"""

    doc_id: int
    kb_id: str
    title: str
    source: str
    mime_type: str
    chunk_count: int = 0
    created_at: datetime = Field(default_factory=datetime.now)


class UploadResponse(BaseModel):
    """上传响应。"""

    ok: bool
    doc_id: int = 0
    kb_id: str = ""
    title: str = ""
    chunks: int = 0
    mime_type: str = ""
    error: str = ""