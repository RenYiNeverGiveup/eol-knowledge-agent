"""内置工具 · 知识库检索（kb_search）。

★ 与 HybridRetriever 复用：直接调现有 Milvus BM25 + 向量 + Reranker。
★ 权限感知：依赖 DocumentPermissionFilter（前置 PermissionNode 已过滤）。

Java 对照：net.acabridge.kb.tools.builtin.KbSearchTool。
"""
from __future__ import annotations

import logging
from typing import Any

from eol_kb.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


def register(registry: ToolRegistry, retriever=None) -> None:
    """注册 kb_search 工具。"""

    async def kb_search(query: str, top_k: int = 5) -> dict[str, Any]:
        """检索企业内部知识库，返回相关文档片段。

        Args:
            query: 用户问题
            top_k: 返回文档数量（默认 5）

        Returns:
            {"docs": [{"doc_id": ..., "score": ..., "snippet": "..."}, ...]}
        """
        if retriever is None:
            logger.warning("[kb_search] retriever 未注入，返回空结果")
            return {"docs": [], "warning": "retriever 未配置"}

        try:
            docs = await retriever.retrieve(query, top_k)
            formatted = [
                {
                    "doc_id": d.get("doc_id"),
                    "score": d.get("score"),
                    "title": d.get("title", ""),
                    "snippet": (d.get("content", "") or "")[:200],
                }
                for d in docs[:top_k]
            ]
            return {"docs": formatted, "count": len(formatted)}
        except Exception as e:
            logger.exception("[kb_search] 检索失败: %s", e)
            return {"docs": [], "error": str(e)}

    registry.tool()(kb_search)