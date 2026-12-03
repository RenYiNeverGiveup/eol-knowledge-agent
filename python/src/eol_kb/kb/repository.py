"""KB + 文档元数据持久化。

★ 存储策略：
- KB 元数据（KbInfo）：JSON 格式存 Redis（key=`kb:meta:{kb_id}`）+ 索引集合（key=`kb:meta:all`）
- 文档元数据（DocumentInfo）：JSON 格式存 Redis（key=`kb:doc:{doc_id}` + `kb:docs:{kb_id}` 集合）
- Redis 不可用时降级为内存 dict（重启丢失）

★ 启动时确保 "default" KB 存在（兼容存量数据）。
"""
from __future__ import annotations

import json
import logging
import secrets
import time
from datetime import datetime
from typing import Any

from eol_kb.kb.models import DocumentInfo, KbInfo

logger = logging.getLogger(__name__)


def _gen_kb_id() -> str:
    """生成 KB ID：kb_ + 6 位随机字母数字。"""
    alphabet = "abcdefghijklmnopqrstuvwxyz0123456789"
    return "kb_" + "".join(secrets.choice(alphabet) for _ in range(6))


class KbRepository:
    """KB + 文档元数据仓库（Redis 优先 + 内存 fallback）。"""

    KEY_KB_META = "kb:meta:{kb_id}"        # KbInfo JSON
    KEY_KB_ALL = "kb:meta:all"             # Set: 全部 kb_id
    KEY_DOC = "kb:doc:{doc_id}"            # DocumentInfo JSON
    KEY_KB_DOCS = "kb:docs:{kb_id}"        # Set: KB 下所有 doc_id
    KEY_DOC_ID_COUNTER = "kb:doc_id:counter"  # 文档 ID 自增计数

    def __init__(self, redis_client: Any | None = None):
        self._redis = redis_client
        # 内存 fallback（结构: {kb_id: KbInfo, doc_id: DocumentInfo}）
        self._mem_kb: dict[str, KbInfo] = {}
        self._mem_docs: dict[int, DocumentInfo] = {}
        self._mem_doc_counter = 10000  # 文档 ID 起始 10000，避免和历史 hash 冲突

    # ==================== KB CRUD ====================

    def ensure_default_kb(self) -> KbInfo:
        """启动时确保 "default" KB 存在（兼容存量数据）。"""
        existing = self.get_kb("default")
        if existing:
            return existing
        kb = KbInfo(
            kb_id="default",
            name="默认知识库",
            description="系统迁移前的存量文档",
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        self._save_kb(kb)
        logger.info("[KbRepository] 已创建默认 KB: default")
        return kb

    def list_kbs(self) -> list[KbInfo]:
        """列出全部 KB（按 updated_at 倒序）。"""
        ids = self._smembers_all()
        kbs: list[KbInfo] = []
        for kid in ids:
            kb = self.get_kb(kid)
            if kb:
                kbs.append(kb)
        kbs.sort(key=lambda x: x.updated_at, reverse=True)
        return kbs

    def get_kb(self, kb_id: str) -> KbInfo | None:
        """获取 KB 信息。"""
        raw = self._get_raw(self.KEY_KB_META.format(kb_id=kb_id))
        if not raw:
            return self._mem_kb.get(kb_id)
        try:
            data = json.loads(raw)
            return KbInfo(**data)
        except Exception as e:
            logger.warning("[KbRepository] 解析 KB JSON 失败 kb_id=%s: %s", kb_id, e)
            return self._mem_kb.get(kb_id)

    def create_kb(self, name: str, description: str = "") -> KbInfo:
        """创建 KB。"""
        kb_id = _gen_kb_id()
        kb = KbInfo(
            kb_id=kb_id,
            name=name,
            description=description,
            doc_count=0,
            chunk_count=0,
            created_at=datetime.now(),
            updated_at=datetime.now(),
        )
        self._save_kb(kb)
        logger.info("[KbRepository] 创建 KB: id=%s name=%s", kb_id, name)
        return kb

    def delete_kb(self, kb_id: str) -> bool:
        """删除 KB（不含文档，文档需自行级联删除）。"""
        if kb_id == "default":
            # 默认 KB 不允许删除，只能清空
            logger.warning("[KbRepository] 拒绝删除默认 KB: default")
            return False
        deleted = self._delete_raw(self.KEY_KB_META.format(kb_id=kb_id))
        self._srem_all(kb_id)
        self._mem_kb.pop(kb_id, None)
        if deleted:
            logger.info("[KbRepository] 删除 KB: %s", kb_id)
            return True
        return kb_id in self._mem_kb

    # ==================== 文档 CRUD ====================

    def list_documents(self, kb_id: str) -> list[DocumentInfo]:
        """列出 KB 下所有文档。"""
        doc_ids = self._smembers_docs(kb_id)
        docs: list[DocumentInfo] = []
        for did in doc_ids:
            d = self.get_document(int(did))
            if d:
                docs.append(d)
        docs.sort(key=lambda x: x.created_at, reverse=True)
        return docs

    def get_document(self, doc_id: int) -> DocumentInfo | None:
        """获取文档信息。"""
        raw = self._get_raw(self.KEY_DOC.format(doc_id=doc_id))
        if not raw:
            return self._mem_docs.get(doc_id)
        try:
            data = json.loads(raw)
            return DocumentInfo(**data)
        except Exception as e:
            logger.warning("[KbRepository] 解析文档 JSON 失败 doc_id=%s: %s", doc_id, e)
            return self._mem_docs.get(doc_id)

    def add_document(
        self,
        kb_id: str,
        title: str,
        source: str,
        mime_type: str,
        chunk_count: int = 0,
    ) -> DocumentInfo:
        """记录一个新文档元数据，doc_id 自动生成。"""
        doc_id = self._next_doc_id()
        doc = DocumentInfo(
            doc_id=doc_id,
            kb_id=kb_id,
            title=title,
            source=source,
            mime_type=mime_type,
            chunk_count=chunk_count,
            created_at=datetime.now(),
        )
        raw = doc.model_dump_json()
        self._set_raw(self.KEY_DOC.format(doc_id=doc_id), raw)
        self._mem_docs[doc_id] = doc
        self._sadd_docs(kb_id, doc_id)
        self._update_kb_stats(kb_id, doc_delta=1, chunk_delta=chunk_count)
        logger.info(
            "[KbRepository] 记录文档: doc_id=%d kb_id=%s title=%s",
            doc_id,
            kb_id,
            title,
        )
        return doc

    def delete_document(self, doc_id: int) -> bool:
        """删除一个文档元数据（不含 Milvus/ES 实体，需调用方级联）。"""
        doc = self.get_document(doc_id)
        if not doc:
            return False
        self._delete_raw(self.KEY_DOC.format(doc_id=doc_id))
        self._srem_docs(doc.kb_id, doc_id)
        self._mem_docs.pop(doc_id, None)
        self._update_kb_stats(doc.kb_id, doc_delta=-1, chunk_delta=-doc.chunk_count)
        return True

    def count_documents(self, kb_id: str) -> int:
        """统计 KB 下文档数。"""
        return len(self._smembers_docs(kb_id))

    # ==================== 内部辅助 ====================

    def _save_kb(self, kb: KbInfo) -> None:
        raw = kb.model_dump_json()
        self._set_raw(self.KEY_KB_META.format(kb_id=kb.kb_id), raw)
        self._sadd_all(kb.kb_id)
        self._mem_kb[kb.kb_id] = kb

    def _update_kb_stats(
        self, kb_id: str, doc_delta: int = 0, chunk_delta: int = 0
    ) -> None:
        """更新文档数与文档数统计。"""
        kb = self.get_kb(kb_id)
        if not kb:
            return
        kb.doc_count = max(0, kb.doc_count + doc_delta)
        kb.chunk_count = max(0, kb.chunk_count + chunk_delta)
        kb.updated_at = datetime.now()
        self._save_kb(kb)

    def _next_doc_id(self) -> int:
        """生成下一个文档 ID（自增）。"""
        try:
            if self._redis:
                new_id = self._redis.incr(self.KEY_DOC_ID_COUNTER)
                return int(new_id)
        except Exception:
            pass
        self._mem_doc_counter += 1
        return self._mem_doc_counter

    # ---------- Redis 操作（降级到内存） ----------

    def _set_raw(self, key: str, value: str) -> None:
        try:
            if self._redis:
                self._redis.set(key, value)
                return
        except Exception as e:
            logger.warning("[KbRepository] Redis SET 失败 key=%s: %s", key, e)
        # 内存 fallback（仅记录 KB/文档 ID）
        if key.startswith(self.KEY_KB_META.format(kb_id="").rstrip(":")):
            pass  # _mem_kb 已在外层 save

    def _get_raw(self, key: str) -> str | None:
        try:
            if self._redis:
                val = self._redis.get(key)
                if isinstance(val, bytes):
                    return val.decode("utf-8")
                return val
        except Exception as e:
            logger.warning("[KbRepository] Redis GET 失败 key=%s: %s", key, e)
        return None

    def _delete_raw(self, key: str) -> bool:
        try:
            if self._redis:
                self._redis.delete(key)
                return True
        except Exception as e:
            logger.warning("[KbRepository] Redis DEL 失败 key=%s: %s", key, e)
        return False

    def _smembers_all(self) -> set[str]:
        try:
            if self._redis:
                members = self._redis.smembers(self.KEY_KB_ALL)
                return {m.decode("utf-8") if isinstance(m, bytes) else m for m in members}
        except Exception as e:
            logger.warning("[KbRepository] Redis SMEMBERS 失败: %s", e)
        return set(self._mem_kb.keys())

    def _sadd_all(self, kb_id: str) -> None:
        try:
            if self._redis:
                self._redis.sadd(self.KEY_KB_ALL, kb_id)
                return
        except Exception:
            pass

    def _srem_all(self, kb_id: str) -> None:
        try:
            if self._redis:
                self._redis.srem(self.KEY_KB_ALL, kb_id)
                return
        except Exception:
            pass

    def _smembers_docs(self, kb_id: str) -> set[int]:
        try:
            if self._redis:
                members = self._redis.smembers(self.KEY_KB_DOCS.format(kb_id=kb_id))
                return {int(m.decode("utf-8") if isinstance(m, bytes) else m) for m in members}
        except Exception as e:
            logger.warning("[KbRepository] Redis SMEMBERS docs 失败: %s", e)
        # 内存 fallback：从 _mem_docs 过滤
        return {d for d, info in self._mem_docs.items() if info.kb_id == kb_id}

    def _sadd_docs(self, kb_id: str, doc_id: int) -> None:
        try:
            if self._redis:
                self._redis.sadd(self.KEY_KB_DOCS.format(kb_id=kb_id), doc_id)
                return
        except Exception:
            pass

    def _srem_docs(self, kb_id: str, doc_id: int) -> None:
        try:
            if self._redis:
                self._redis.srem(self.KEY_KB_DOCS.format(kb_id=kb_id), doc_id)
                return
        except Exception:
            pass