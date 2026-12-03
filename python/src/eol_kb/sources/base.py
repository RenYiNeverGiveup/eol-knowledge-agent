"""文档源抽象基类（5 套适配器：飞书 / 钉钉 / Confluence / SharePoint / 文件服务器）。"""
from __future__ import annotations

import abc
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, AsyncIterator


@dataclass
class DocumentMeta:
    """文档元数据（4 套源统一抽象）"""

    doc_id: str
    source: str  # feishu / dingtalk / confluence / sharepoint / file_server / upload
    title: str
    url: str = ""
    updated_at: datetime | None = None
    # ★ 权限元数据（核心）
    visible_dept_ids: list[int] = field(default_factory=list)
    security_level: str = "internal"  # public / internal / confidential
    required_perms: list[str] = field(default_factory=list)
    visible_user_ids: list[int] = field(default_factory=list)
    # 文档原始内容
    raw_content: bytes | None = None
    mime_type: str = ""
    # ★ v4: 所属知识库（默认 "default"，兼容存量数据）
    kb_id: str = "default"


class DocumentSource(abc.ABC):
    """文档源抽象基类"""

    source_name: str = "base"

    @abc.abstractmethod
    async def fetch_all(self) -> AsyncIterator[DocumentMeta]:
        """全量拉取所有文档（定时任务每天 02:00 调用）"""

    @abc.abstractmethod
    async def fetch_incremental(self, since: datetime) -> AsyncIterator[DocumentMeta]:
        """增量拉取（基于上次同步时间戳）"""

    @abc.abstractmethod
    async def watch_webhook(self, callback):
        """监听 Webhook 变更（飞书/钉钉有变更通知）"""

    async def aclose(self):
        """关闭资源（HTTP 客户端等）"""