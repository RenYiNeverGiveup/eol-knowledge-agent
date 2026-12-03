"""BGE-reranker-v2-m3 重排器（Python 端）。

与 Java 端 BgeReranker.java 同构：
- Cross-encoder 架构（query + doc 一起编码）
- 只对 Top-K 精排（成本高）
- 模型可走本地 transformers 或 HTTP 推理服务
"""
from __future__ import annotations

import logging
import math
from typing import Any

logger = logging.getLogger(__name__)


class BgeReranker:
    """BGE-reranker 重排器（支持本地 + HTTP 两种模式）。"""

    def __init__(self, mode: str = "http", http_url: str | None = None, model_path: str | None = None):
        """
        :param mode: 'local'（transformers 加载）或 'http'（HTTP 推理服务）
        :param http_url: HTTP 推理服务地址（如 http://127.0.0.1:8080/rerank）
        :param model_path: 本地模型路径（如 /opt/models/bge-reranker-v2-m3）
        """
        self.mode = mode
        self.http_url = http_url
        self.model_path = model_path
        self._pipeline = None
        if mode == "local":
            self._init_local()

    def _init_local(self) -> None:
        try:
            from transformers import AutoModelForSequenceClassification, AutoTokenizer
            import torch

            self._tokenizer = AutoTokenizer.from_pretrained(self.model_path or "BAAI/bge-reranker-v2-m3")
            self._model = AutoModelForSequenceClassification.from_pretrained(self.model_path or "BAAI/bge-reranker-v2-m3")
            self._model.eval()
            if torch.cuda.is_available():
                self._model = self._model.cuda()
            logger.info("[BgeReranker] 本地模型加载完成")
        except Exception as e:
            logger.error("[BgeReranker] 本地模型加载失败: %s", e)
            self.mode = "http"

    def rerank(self, query: str, candidates: list[dict[str, Any]], top_k: int) -> list[dict[str, Any]]:
        """重排候选文档，返回 Top-K。

        :param query: 用户查询
        :param candidates: 候选文档列表，每项需含 content 字段
        :param top_k: 返回数量
        """
        if not candidates:
            return []

        try:
            scores = self._score(query, [c.get("content", "") for c in candidates])
        except Exception as e:
            logger.error("[BgeReranker] 重排失败，回退原序: %s", e)
            return candidates[:top_k]

        # 按分数降序排
        indexed = sorted(enumerate(candidates), key=lambda x: scores[x[0]], reverse=True)
        reranked: list[dict[str, Any]] = []
        for idx, doc in indexed[:top_k]:
            new_doc = dict(doc)
            new_doc["rerankScore"] = scores[idx]
            reranked.append(new_doc)
        return reranked

    def _score(self, query: str, docs: list[str]) -> list[float]:
        """计算 query vs 每个 doc 的相关性分数（0-1）。"""
        if self.mode == "http":
            return self._score_http(query, docs)
        return self._score_local(query, docs)

    def _score_local(self, query: str, docs: list[str]) -> list[float]:
        import torch

        pairs = [[query, d] for d in docs]
        with torch.no_grad():
            inputs = self._tokenizer(
                pairs,
                padding=True,
                truncation=True,
                return_tensors="pt",
                max_length=512,
            )
            if torch.cuda.is_available():
                inputs = {k: v.cuda() for k, v in inputs.items()}
            scores = self._model(**inputs, return_dict=True).logits.view(-1).float()
            scores = torch.sigmoid(scores).cpu().tolist()
        return [float(s) for s in scores]

    def _score_http(self, query: str, docs: list[str]) -> list[float]:
        import httpx

        if not self.http_url:
            raise ValueError("http_url is required in HTTP mode")
        resp = httpx.post(
            self.http_url,
            json={"query": query, "docs": docs},
            timeout=30.0,
        )
        resp.raise_for_status()
        data = resp.json()
        return [float(s) for s in data.get("scores", [])]
