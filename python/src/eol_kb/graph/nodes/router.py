"""Router 节点 · 意图分类。

Java 对照：java/src/main/java/net/acabridge/kb/graph/nodes/RouterNode.java
"""
from __future__ import annotations

import logging
from typing import Any

from langchain_core.messages import HumanMessage
from langchain_openai import ChatOpenAI

from eol_kb.graph.state import KnowledgeState

logger = logging.getLogger(__name__)


class RouterNode:
    """意图分类节点：hr / it / product / code / chat"""

    PROMPT_TEMPLATE = """你是意图分类器。判断用户问题属于哪个类别（只返回类别名，不加标点）：
- hr（人事/制度/请假/报销/薪资）
- it（IT支持/账号/权限/设备）
- product（产品/功能/使用）
- code（代码/API/技术）
- chat（闲聊/其他）

用户问题：{query}

类别："""

    VALID_INTENTS = {"hr", "it", "product", "code", "chat"}

    def __init__(self, llm: ChatOpenAI | None = None):
        self.llm = llm or ChatOpenAI(model="qwen-plus", temperature=0)

    async def __call__(self, state: KnowledgeState) -> dict[str, Any]:
        query = state.get("query", "")
        try:
            prompt = self.PROMPT_TEMPLATE.format(query=query)
            result = await self.llm.ainvoke([HumanMessage(content=prompt)])
            intent = result.content.strip().lower()
            if intent not in self.VALID_INTENTS:
                intent = "chat"
            logger.debug("[RouterNode] query='%s' -> intent=%s", query, intent)
            return {"intent": intent}
        except Exception as e:
            logger.error("[RouterNode] 分类失败，降级为 chat: %s", e)
            return {"intent": "chat"}