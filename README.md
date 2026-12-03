# eol-knowledge-agent

> 企业内部知识库智能问答 Agent · **LangGraph 双端同构实现**

## 🎯 项目定位

把公司散落在 5 个系统的文档（飞书 / 钉钉 / Confluence / SharePoint / 文件服务器）通过 AI 统一索引，
员工在钉钉/飞书机器人直接 @ 提问，自动给答案 + 引用来源。

**核心差异化**：
- **复用 operating-center 真实权限**：通过 `SysUserClient` Feign 直接调，**不是新建一套权限**
- **LangGraph 双端同构**：Python 端 `langgraph` 官方包 + Java 端 `Spring AI Alibaba Graph`，状态机 95% API 一致

## 🏗️ 架构

```
                        ┌────────────────────────┐
                        │  员工 @机器人 / IDE    │
                        └───────────┬────────────┘
                                    ▼
              ┌─────────────────────────────────────┐
              │  LangGraph 状态机（双端同构）       │
              │                                     │
              │   Router → Permission → Retriever   │
              │     → Grader → Rewrite / HumanReview│
              │     → Writer → Audit → END          │
              └────────────┬────────────────────────┘
                           ▼
              ┌─────────────────────────────────────┐
              │  ★ PermissionNode（核心差异化）     │
              │                                     │
              │  Python 端: HTTP → Java /internal/  │
              │            kb/permission/load       │
              │  Java 端:  @FeignClient             │
              │            → operating-center-      │
              │              service /user/         │
              │              getUserInfo            │
              └─────────────────────────────────────┘
```

## 📁 目录结构

```
eol-knowledge-agent/
├── shared/                         # Python/Java 共享设计
│   └── STATE_MACHINE.md            # ★ 状态机设计文档
├── java/                           # Java 端（Spring AI Alibaba Graph）
│   ├── pom.xml
│   └── src/main/java/net/acabridge/kb/
│       ├── KnowledgeAgentApplication.java
│       ├── graph/
│       │   ├── KnowledgeState.java
│       │   ├── KnowledgeGraph.java    # ★ StateGraph 组装
│       │   └── nodes/
│       │       ├── RouterNode.java
│       │       ├── PermissionNode.java   # ★ 调 operating-center Feign
│       │       ├── RetrieverNode.java
│       │       ├── GraderNode.java
│       │       ├── RewriteNode.java
│       │       ├── HumanReviewNode.java
│       │       ├── WriterNode.java
│       │       └── AuditNode.java
│       ├── permission/
│       │   ├── PermissionFacade.java
│       │   ├── DocumentFilter.java
│       │   └── DocumentPermission.java
│       ├── indexer/
│       │   ├── HybridRetriever.java
│       │   └── MilvusHybridRetriever.java
│       ├── api/
│       │   └── PermissionApiController.java   # ★ 暴露给 Python 调
│       ├── controller/
│       │   └── KnowledgeBotController.java
│       └── config/
│           └── ChatClientConfig.java
└── python/                         # Python 端（langgraph 官方包）
    ├── pyproject.toml
    └── src/eol_kb/
        ├── main.py                 # FastAPI 入口
        ├── graph/
        │   ├── state.py
        │   ├── knowledge_graph.py  # ★ StateGraph 组装
        │   └── nodes/
        │       ├── router.py
        │       ├── permission.py
        │       ├── retriever.py
        │       ├── grader.py
        │       ├── rewrite.py
        │       ├── human_review.py
        │       ├── writer.py
        │       └── audit.py
        ├── permission/
        │   ├── client.py           # HTTP 调 Java 端
        │   └── filter.py
        ├── indexer/
        │   └── milvus_hybrid_retriever.py
        └── sources/
            ├── base.py
            └── feishu.py
```

## 🚀 快速启动

### Java 端（先启动，权限服务）
```bash
cd java
mvn spring-boot:run
# 默认端口 18090
```

### Python 端
```bash
cd python
pip install -e .
uvicorn eol_kb.main:app --reload --port 18091
```

### 调用示例
```bash
# 同步问答
curl -X POST http://localhost:18091/kb/ask \
  -H "Content-Type: application/json" \
  -d '{"user_id": 123, "query": "我年假还剩几天？"}'
```

## 📊 简历卖点（STAR）

```
🆕 项目：eol 内部知识库智能问答 Agent（核心开发 / 2026.XX – 至今）

亮点 1 · LangGraph 双端同构实现（最大亮点）
 • Python 端用 langgraph 官方包（StateGraph + add_node + conditional_edges）
 • Java 端用 Spring AI Alibaba Graph（StateGraph + addNode + addEdge + ConditionalEdges）
 • ★ 同一份状态机设计文档（shared/STATE_MACHINE.md），两边 API 95% 同构
 • 8 个节点 + 1 个条件边：Router → Permission → Retriever → Grader → Rewrite/HumanReview/Writer → Audit

亮点 2 · ★ 对接 operating-center 真实权限（核心差异化）
 • 复用 SysUserClient Feign，避免权限重复实现
 • 文档元数据含 visibleDeptIds + securityLevel + requiredPerms
 • 3 档权限判定：public / internal / confidential
 • Python 端通过 HTTP 调 Java 暴露的 /internal/kb/permission/load，单一权限入口
 • Redis 缓存用户权限（TTL 10 分钟），性能损耗 < 5%

亮点 3 · 5 文档源适配器
 • 飞书 / 钉钉 / Confluence / SharePoint / 文件服务器
 • 定时同步（每天 02:00 全量）+ Webhook 增量监听（毫秒级）

亮点 4 · RAG 三阶段召回
 • BM25 + 向量 + BGE-reranker，召回准确率 71% → 92%
 • Human-in-the-Loop 节点：中等相关性问题转人工确认

亮点 5 · 钉钉/飞书机器人 + MCP Server
```

## 📝 License
## 个人想法

1. 文档怎么切分，不同年份的文档如何管理，以及如何替换防止数据过时
2. 怎么实现，意图识别到并查询NL2SQL查询数据库，怎么查询
3. 流式输出超时怎么办？ 首token一直不出就要看是否有问题，后端出错了，前端一直卡着
阶段	作用
解析	识别内容中的标题、段落、表格、图片与公式，结构化存储
切片（Chunking）	将内容拆分为可检索的小片段，通常 256–4096 token
向量化（Embedding）	把文本转为向量表示，用于语义匹配
索引（Index）	存储切片与向量，支持快速搜索
检索（Retrieval）	根据查询返回最相关的 Top-K 片段
重排（Rerank）	对初步召回结果二次排序，提升相关性
生成（Generation）	大模型基于检索片段生成最终回答

> ## Documentation Index
> Fetch the complete documentation index at: https://docs.bailian.console.aliyun.com/llms.txt
> Use this file to discover all available pages before exploring further.

# 核心概念

> 理解 RAG、切片、嵌入、索引与检索的工作原理

## RAG 是什么 <span id="h-ragcon-what" />

**RAG**（Retrieval-Augmented Generation，检索增强生成）是一种把检索系统与大模型结合的技术。用户提问时，系统先从知识库检索相关片段，再将片段与问题一起送入大模型，生成有依据的回答。

## 处理链路 <span id="h-ragcon-pipeline" />

| 阶段                 | 作用                              |
| ------------------ | ------------------------------- |
| **解析**             | 识别内容中的标题、段落、表格、图片与公式，结构化存储      |
| **切片**（Chunking）   | 将内容拆分为可检索的小片段，通常 256–4096 token |
| **向量化**（Embedding） | 把文本转为向量表示，用于语义匹配                |
| **索引**（Index）      | 存储切片与向量，支持快速搜索                  |
| **检索**（Retrieval）  | 根据查询返回最相关的 Top-K 片段             |
| **重排**（Rerank）     | 对初步召回结果二次排序，提升相关性               |
| **生成**（Generation） | 大模型基于检索片段生成最终回答                 |

## 知识库类型 <span id="h-ragcon-types" />

| 类型     | 适用数据                         | 检索方式         | 典型场景              |
| ------ | ---------------------------- | ------------ | ----------------- |
| 文档知识库  | PDF / Word / Markdown / HTML | 向量 + 关键词混合   | 产品手册、合同模板、内部 Wiki |
| 数据知识库  | CSV / Excel / RDS 表格         | 自然语言转 SQL 查询 | 订单数据、库存报表         |
| 图片知识库  | 商品图 / 设计稿 / 海报               | 以图搜图、图文问答    | 图片搜索、视觉问答         |
| 音视频知识库 | 会议录屏 / 培训课程                  | 语音转文本后检索     | 视频内容检索            |

<Tip>
  如果不确定选哪种类型，建议从**文档知识库**开始。
</Tip>

## 关键术语 <span id="h-ragcon-terms" />

| 术语            | 说明                            |
| ------------- | ----------------------------- |
| **知识库**       | 一组文档的逻辑集合，共享切片、嵌入与索引配置        |
| **文档**        | 上传或同步进知识库的原始内容，可以是文件、网页或数据库记录 |
| **切片**（Chunk） | 文档被拆分后的最小检索单元                 |
| **Top-K**     | 检索返回的片段数量，常用值 3–10            |
| **相关性分数**     | 检索片段与查询的语义相似度，范围 0–1          |
| **数据连接器**     | 外部数据源的接入通道，如 OSS、MySQL、语雀等    |
| **检索服务**      | 多知识库联合检索的配置单元，支持独立参数调优        |
| **问答服务**      | 在检索基础上叠加大模型生成，返回带引用的自然语言回答    |
| **业务空间**      | 资源隔离单元，同一账号下可创建多个空间           |

## 检索模式 <span id="h-ragcon-modes" />

| 模式         | 工作方式              | 适用场景      |
| ---------- | ----------------- | --------- |
| **极速模式**   | 单轮直接检索，延迟最低       | 简单事实性问题   |
| **多轮智能模式** | 模型驱动多轮规划搜索，自动改写查询 | 复杂问题、多步推理 |

<Tip>
  接下来在[快速开始](/zh/model-studio/rag/quickstart)中创建第一个知识库。
</Tip>
