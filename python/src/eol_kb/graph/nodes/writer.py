"""Writer 节点 · 答案生成。

Java 对照：java/src/main/java/net/acabridge/kb/graph/nodes/WriterNode.java
"""
from __future__ import annotations

import logging
from typing import Any

from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI

from eol_kb.graph.state import KnowledgeState

logger = logging.getLogger(__name__)


class WriterNode:
    """答案生成节点：含 [docId, page] 引用标记。"""

    PROMPT_TEMPLATE = """你是企业内部知识库助手。基于以下文档回答用户问题。

要求：
1. 每个事实必须标注来源，格式：[docId=X, page=Y]
2. 不要编造信息，文档未涉及的内容直接说"未找到相关信息"
3. 引用文档 ID 用上面文档编号即可

=== 文档 ===
{context}

=== 问题 ===
{query}

=== 答案 ==="""

    def __init__(self, llm: ChatOpenAI | None = None):
        self.llm = llm or ChatOpenAI(model="qwen-plus", temperature=0.3)

    async def __call__(self, state: KnowledgeState) -> dict[str, Any]:
        query = state.get("query", "")
        graded_docs = state.get("graded_docs", []) or []

        if not graded_docs:
            return {
                "answer": "未找到相关信息",
                "cited_doc_ids": [],
            }

        context = self._format_docs(graded_docs)
        prompt = self.PROMPT_TEMPLATE.format(context=context, query=query)

        try:
            result = await self.llm.ainvoke([HumanMessage(content=prompt)])
            answer = result.content.strip()
            cited_ids = [int(d.get("docId", 0)) for d in graded_docs if d.get("docId")]
            logger.debug(
                "[WriterNode] answer 长度=%d, 引用 %d 篇",
                len(answer), len(cited_ids),
            )
            return {
                "answer": answer,
                "cited_doc_ids": cited_ids,
            }
        except Exception as e:
            logger.error("[WriterNode] 生成失败: %s", e)
            return {"answer": "抱歉，答案生成失败"}

    @staticmethod
    def _format_docs(docs: list[dict[str, Any]]) -> str:
        lines = []
        for doc in docs:
            doc_id = doc.get("docId", "?")
            title = doc.get("title", "")
            content = doc.get("content", "")
            lines.append(f"[文档 {doc_id}] {title}\n{content}")
        return "\n\n".join(lines)