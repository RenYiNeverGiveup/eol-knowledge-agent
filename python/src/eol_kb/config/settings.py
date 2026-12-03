"""统一配置：pydantic-settings + 环境变量注入。

★ 设计原则：
- env_prefix="EOL_" 避免与系统变量冲突
- 所有超时/限额/阈值集中此处，方便调优
- Java 端对照 resources/application.yml，字段命名 1:1
"""
from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """eol-knowledge-agent 全局配置。

    加载优先级：环境变量 > .env 文件 > 默认值
    """

    model_config = SettingsConfigDict(
        env_prefix="EOL_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # ===== LLM 配置 =====
    llm_model: str = Field(default="qwen-plus", description="LLM 模型名")
    llm_temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    dashscope_api_key: str = Field(default="", description="DashScope API Key")
    dashscope_base_url: str = Field(
        default="https://dashscope.aliyuncs.com/compatible-mode/v1"
    )

    # ===== Embedding / 向量库（迁移到 ES dense_vector，移除 Milvus） =====
    embedding_model: str = Field(default="text-embedding-v3")
    embedding_dim: int = Field(default=1024)
    redis_url: str = Field(default="redis://127.0.0.1:6379/0")

    # ===== ES（BM25 + dense_vector + knn 一站式）=====
    es_url: str = Field(default="http://127.0.0.1:9200")
    es_username: str = Field(default="")
    es_password: str = Field(default="")
    # ES dense_vector 字段配置
    es_embedding_dim: int = Field(default=1024, ge=64, le=4096, description="dense_vector dims")
    es_hnsw_m: int = Field(default=16, ge=4, le=64, description="HNSW M 参数")
    es_hnsw_ef_construction: int = Field(default=200, ge=10, le=1000)
    es_hnsw_ef_search: int = Field(default=64, ge=10, le=1000)
    es_knn_num_candidates: int = Field(default=100, ge=10, le=10000, description="knn num_candidates（> k）")

    # ===== Reranker =====
    bge_mode: str = Field(default="http")
    bge_http_url: str = Field(default="http://127.0.0.1:8080/rerank")
    bge_model_path: str = Field(default="")

    # ===== Hybrid Retrieval 权重 =====
    bm25_weight: float = Field(default=0.4, ge=0.0, le=1.0)
    vector_weight: float = Field(default=0.6, ge=0.0, le=1.0)
    retriever_top_k: int = Field(default=20, ge=1)

    # ===== 权限服务（Java 端 Feign） =====
    java_base_url: str = Field(default="http://kb-java-service")
    permission_cache_ttl_seconds: int = Field(default=600, ge=1)

    # ===== Human Review =====
    review_timeout_seconds: int = Field(default=300, ge=1)
    kb_approval_chat_id: str = Field(default="")

    # ===== 审计 =====
    audit_es_url: str = Field(default="http://127.0.0.1:9200")
    audit_es_index: str = Field(default="kb_audit_log")
    audit_es_enabled: bool = Field(default=True)
    audit_mysql_enabled: bool = Field(default=False)
    audit_mysql_dsn: str = Field(default="")

    # ★ ===== Agentic 范式扩展（新）=====
    react_max_steps: int = Field(default=6, ge=1, description="ReAct 最大步数")
    react_loop_threshold: int = Field(
        default=3, ge=2, description="ReAct 循环检测窗口（连续 N 次相同 action 触发终止）"
    )
    plan_max_steps: int = Field(default=8, ge=1, description="Plan-Execute 总步骤上限")
    plan_replan_interval: int = Field(
        default=2, ge=1, description="Plan-Execute 每 N 步触发 Replan"
    )

    # ★ ===== Context Management（新）=====
    token_window_max: int = Field(default=4000, ge=256, description="上下文 token 上限")
    token_window_compress_ratio: float = Field(
        default=0.7, ge=0.1, le=1.0, description="超限压缩比（保留 70%）"
    )
    short_term_max_messages: int = Field(default=10, ge=1)
    long_term_ttl_days: int = Field(default=90, ge=1)

    # ★ ===== Tool Registry（New）=====
    tool_default_timeout_seconds: int = Field(default=30, ge=1)
    tool_concurrency_limit: int = Field(default=8, ge=1)

    # ★ ===== Agentic 路由策略（New）=====
    agentic_route_keywords: str = Field(
        default="帮我,规划,执行,分析,对比,计算",
        description="Router 后触发 Agentic 分支的关键词（逗号分隔）",
    )

    # ★ ===== v4: KB 管理 / Web SPA 配置 =====
    web_dist_path: str = Field(
        default="web/dist",
        description="前端 SPA 构建产物路径（相对项目根 python/）",
    )
    enable_spa: bool = Field(default=True, description="是否启用 SPA 静态托管")

    upload_dir: str = Field(
        default="data/uploads",
        description="上传文件暂存目录（演示模式可不开）",
    )
    max_upload_mb: int = Field(default=50, ge=1, le=500)

    kb_milvus_collection_prefix: str = Field(
        default="kb_chunk_",
        description="【已废弃】KB 独立 Milvus collection 前缀（v5 起改用 ES dense_vector + kbId 过滤）",
    )
    kb_es_index_prefix: str = Field(default="kb_doc_chunk_")

    stream_keepalive_seconds: float = Field(
        default=15.0,
        description="SSE keepalive 间隔",
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """单例 Settings（lru_cache 保证全应用只读一次 .env）。"""
    return Settings()