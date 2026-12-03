"""文件上传服务。

★ v4 新增：复用 DocumentSyncService.ingest_document(meta) 把上传文件
按 MIME 类型路由到现有 6 个 Parser 之一，解析 → 切片 → Embedding → Milvus + ES。

★ MIME 嗅探：
- 优先使用 python-magic（精确）；不可用时退化用 mimetypes（按文件后缀）。
"""
from __future__ import annotations

import logging
import mimetypes
import os
from typing import Any

from eol_kb.kb.models import DocumentInfo, UploadResponse
from eol_kb.kb.repository import KbRepository
from eol_kb.parser.document_parser import DocumentParser
from eol_kb.parser.docx_parser import DocxParser
from eol_kb.parser.image_parser import ImageParser
from eol_kb.parser.markdown_parser import MarkdownParser
from eol_kb.parser.pdf_parser import PdfParser
from eol_kb.parser.pptx_parser import PptxParser
from eol_kb.parser.xlsx_parser import XlsxParser
from eol_kb.sources.base import DocumentMeta
from eol_kb.sync.document_sync_service import DocumentSyncService

logger = logging.getLogger(__name__)


# 全局默认 parser 注册表（懒加载，首次构造时实例化）
_DEFAULT_PARSERS: list[DocumentParser] | None = None


def _get_default_parsers() -> list[DocumentParser]:
    """获取默认 parser 列表（懒加载）。"""
    global _DEFAULT_PARSERS
    if _DEFAULT_PARSERS is None:
        _DEFAULT_PARSERS = [
            PdfParser(),
            DocxParser(),
            XlsxParser(),
            PptxParser(),
            MarkdownParser(),
            ImageParser(),
        ]
    return _DEFAULT_PARSERS


def _sniff_mime(filename: str, content_type: str | None) -> str:
    """嗅探 MIME 类型，优先尝试 python-magic，回退 mimetypes。"""
    # 1. 优先 client 提供的 Content-Type
    if content_type and content_type != "application/octet-stream":
        return content_type

    # 2. python-magic（按文件头嗅探）
    try:
        import magic  # type: ignore

        with open(filename, "rb") as f:
            head = f.read(2048)
        detected = magic.from_buffer(head, mime=True)
        if detected:
            return detected
    except Exception:
        pass

    # 3. mimetypes（按后缀）
    mime, _ = mimetypes.guess_type(filename)
    return mime or "application/octet-stream"


class UploadService:
    """文件上传 → 解析 → 入库服务。"""

    def __init__(
        self,
        sync_service: DocumentSyncService | None,
        repo: KbRepository,
        parsers: list[DocumentParser] | None = None,
    ):
        self.sync_service = sync_service
        self.repo = repo
        self.parsers = parsers or _get_default_parsers()

    async def upload(
        self,
        file_bytes: bytes,
        filename: str,
        content_type: str | None,
        kb_id: str,
        user_id: int = 1,
    ) -> UploadResponse:
        """上传一个文件 → 解析 → 入库（Milvus + ES）。

        Args:
            file_bytes: 文件二进制内容
            filename: 文件名（含扩展名）
            content_type: 客户端声明的 MIME（可为空）
            kb_id: 目标知识库 ID
            user_id: 上传者用户 ID（写入权限元数据）

        Returns:
            UploadResponse: 包含 doc_id / chunks / 错误信息
        """
        # 0. 校验 KB 存在
        kb = self.repo.get_kb(kb_id)
        if not kb:
            return UploadResponse(ok=False, error=f"KB 不存在: {kb_id}")

        # 1. MIME 嗅探
        mime_type = content_type or "application/octet-stream"
        if not mime_type or mime_type == "application/octet-stream":
            guessed, _ = mimetypes.guess_type(filename)
            mime_type = guessed or "application/octet-stream"

        # 2. 选 parser
        parser = next((p for p in self.parsers if p.supports(mime_type)), None)
        if not parser:
            return UploadResponse(
                ok=False,
                kb_id=kb_id,
                title=filename,
                mime_type=mime_type,
                error=f"暂不支持的文件类型: {mime_type}",
            )

        # 3. 解析
        try:
            text = parser.parse(file_bytes)
        except Exception as e:
            logger.exception("[UploadService] 解析失败 filename=%s: %s", filename, e)
            return UploadResponse(
                ok=False,
                kb_id=kb_id,
                title=filename,
                mime_type=mime_type,
                error=f"解析失败: {e}",
            )
        if not text or not text.strip():
            return UploadResponse(
                ok=False,
                kb_id=kb_id,
                title=filename,
                mime_type=mime_type,
                error="文件解析后内容为空",
            )

        # 4. 走 DocumentSyncService 嵌入 + 入库
        # 先检查 sync_service 可用
        if self.sync_service is None:
            return UploadResponse(
                ok=False,
                kb_id=kb_id,
                title=filename,
                mime_type=mime_type,
                error="DocumentSyncService 未启动（需 Milvus / ES / Embedding 服务在线）",
            )

        # 在仓库预占 doc_id
        doc_info = self.repo.add_document(
            kb_id=kb_id,
            title=filename,
            source="upload",
            mime_type=mime_type,
            chunk_count=0,  # 后续根据实际切分数修正
        )

        meta = DocumentMeta(
            doc_id=str(doc_info.doc_id),
            source="upload",
            title=filename,
            url="",
            visible_dept_ids=[],  # 上传的文档默认对所有部门可见
            security_level="internal",
            required_perms=[],
            visible_user_ids=[user_id],
            raw_content=file_bytes,
            mime_type=mime_type,
            kb_id=kb_id,
        )
        try:
            await self.sync_service.ingest_document(meta)
        except Exception as e:
            logger.exception("[UploadService] 入库失败 filename=%s: %s", filename, e)
            self.repo.delete_document(doc_info.doc_id)
            return UploadResponse(
                ok=False,
                kb_id=kb_id,
                title=filename,
                mime_type=mime_type,
                error=f"入库失败: {e}",
            )

        # 估算切片数（按 800 字 / chunk 估算；后续可读 Milvus 实际数）
        approx_chunks = max(1, len(text) // 800)
        # 修正 KB 统计
        kb_info = self.repo.get_kb(kb_id)
        if kb_info:
            # 增量更新 chunk_count
            self.repo._update_kb_stats(kb_id, doc_delta=0, chunk_delta=approx_chunks)

        logger.info(
            "[UploadService] 上传成功 doc_id=%d kb_id=%s filename=%s chunks≈%d",
            doc_info.doc_id,
            kb_id,
            filename,
            approx_chunks,
        )
        return UploadResponse(
            ok=True,
            doc_id=doc_info.doc_id,
            kb_id=kb_id,
            title=filename,
            chunks=approx_chunks,
            mime_type=mime_type,
        )