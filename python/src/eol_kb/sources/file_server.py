"""文件服务器文档源适配器（本地文件 / NFS / SMB 挂载）。"""
from __future__ import annotations

import hashlib
import logging
import os
from datetime import datetime
from pathlib import Path
from typing import Any, AsyncIterator, Callable

from eol_kb.sources.base import DocumentMeta, DocumentSource

logger = logging.getLogger(__name__)

SUPPORTED_EXTS = {
    ".pdf",
    ".docx",
    ".xlsx",
    ".pptx",
    ".md",
    ".txt",
    ".png",
    ".jpg",
    ".jpeg",
}


class FileServerSource(DocumentSource):
    """文件服务器文档源（本地 / NFS / SMB 挂载点扫描）。"""

    source_name = "file_server"

    def __init__(self, root_path: str):
        self.root_path = Path(root_path)
        if not self.root_path.exists():
            logger.warning("[FileServerSource] 根目录不存在: %s", root_path)

    async def fetch_all(self) -> AsyncIterator[DocumentMeta]:
        """全量扫描根目录。"""
        logger.info("[FileServerSource] 全量扫描 root=%s", self.root_path)
        if not self.root_path.is_dir():
            return

        total = 0
        for path in self.root_path.rglob("*"):
            if not path.is_file():
                continue
            if path.suffix.lower() not in SUPPORTED_EXTS:
                continue
            meta = self._build_meta(path)
            if meta:
                yield meta
                total += 1
        logger.info("[FileServerSource] 全量扫描完成 共 %d 篇", total)

    async def fetch_incremental(self, since: datetime) -> AsyncIterator[DocumentMeta]:
        """按 mtime > since 增量。"""
        logger.info("[FileServerSource] 增量扫描 since=%s", since)
        since_ts = since.timestamp()
        if not self.root_path.is_dir():
            return

        for path in self.root_path.rglob("*"):
            if not path.is_file() or path.suffix.lower() not in SUPPORTED_EXTS:
                continue
            try:
                if path.stat().st_mtime > since_ts:
                    meta = self._build_meta(path)
                    if meta:
                        yield meta
            except OSError as e:
                logger.warning("[FileServerSource] stat 失败 path=%s: %s", path, e)

    async def watch_webhook(self, callback: Callable[[dict[str, Any]], None]) -> None:
        """文件服务器无原生 Webhook，由 APScheduler 定时扫描替代。"""
        logger.info("[FileServerSource] 无 Webhook，依赖定时扫描")

    def _build_meta(self, path: Path) -> DocumentMeta | None:
        try:
            relative = str(path.relative_to(self.root_path))
            doc_id = hashlib.md5(str(path.resolve()).encode()).hexdigest()[:16]
            stat = path.stat()

            # 从路径推断权限（与 Java 端一致）
            security_level = "internal"
            if "/confidential/" in relative or relative.startswith("confidential/"):
                security_level = "confidential"
            elif "/public/" in relative or relative.startswith("public/"):
                security_level = "public"

            with open(path, "rb") as f:
                content = f.read()

            return DocumentMeta(
                doc_id=doc_id,
                source=self.source_name,
                title=path.name,
                url=path.as_uri(),
                updated_at=datetime.fromtimestamp(stat.st_mtime),
                security_level=security_level,
                raw_content=content,
                mime_type=self._guess_mime(path.suffix),
            )
        except Exception as e:
            logger.error("[FileServerSource] 构造 meta 失败 path=%s: %s", path, e)
            return None

    @staticmethod
    def _guess_mime(suffix: str) -> str:
        mapping = {
            ".pdf": "application/pdf",
            ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
            ".md": "text/markdown",
            ".txt": "text/plain",
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
        }
        return mapping.get(suffix.lower(), "application/octet-stream")

    async def aclose(self) -> None:
        pass
