# eol-knowledge-agent · 共享 API 规格（Python/Java 双端对齐）

> **核心原则**：HTTP 接口、请求/响应字段、错误码、命名风格在 Java（Spring Boot）和 Python（FastAPI）端保持一致。
> **文档版本**：v1.0 · 2026-09-14

---

## 一、HTTP 接口清单

### 1.1 业务接口（面向终端用户 / IM Bot）

| Method | Path | 入参 | 出参 | 用途 |
|--------|------|------|------|------|
| POST | `/kb/ask` | `AskRequest` | `AskResponse` | 知识库问答（Web / 内部调用） |
| POST | `/kb/bot/dingtalk` | 钉钉回调 payload | Markdown message | 钉钉机器人 webhook |
| POST | `/kb/bot/feishu` | 飞书回调 payload | JSON message | 飞书机器人 webhook |
| POST | `/kb/review/decide` | `ReviewDecideRequest` | `{status}` | 提交审批决策 |
| POST | `/kb/review/pending` | - | `{items, total}` | 待审批列表 |
| GET | `/health` | - | `{status, version}` | 健康检查 |

### 1.2 内部接口（跨服务调用）

| Method | Path | 用途 | 调用方 |
|--------|------|------|--------|
| POST | `/internal/kb/permission/load` | 加载用户权限（Python 端调 Java） | Python LangGraph |
| POST | `/internal/kb/sync/full` | 触发全量同步 | 运维 / 调度 |
| POST | `/internal/kb/sync/incremental?source=&since=` | 触发增量同步 | IM Webhook |

---

## 二、数据模型（共享）

### 2.1 AskRequest
```json
{
  "userId": 12345,                       // 必填 · Long
  "query": "年假有几天？",                 // 必填 · String
  "chatHistory": [...],                   // 可选 · List<Map>
  "threadId": "user-12345-1726000000"    // 可选 · 用于 LangGraph checkpoint
}
```

### 2.2 AskResponse
```json
{
  "answer": "公司年假标准为...",           // String
  "intent": "hr",                         // String · 意图分类
  "citedDocIds": [1001, 1002],           // List<Long> · 引用文档 ID
  "durationMs": 1234                      // Long · 总耗时
}
```

### 2.3 ReviewDecideRequest
```json
{
  "reviewId": "a1b2c3d4e5f6",             // String · 审批单 ID
  "decision": "approved",                  // String · approved | rejected
  "approver": "张三",                      // String · 审批人
  "comment": "内容准确，同意发布"           // String · 可选备注
}
```

### 2.4 钉钉回调 payload（简化）
```json
{
  "content": {"text": "@机器人 年假有几天？"},
  "senderId": "12345",
  "senderNick": "李四",
  "timestamp": "1726000000",
  "sign": "..."
}
```

### 2.5 钉钉回复 Markdown
```json
{
  "msgtype": "markdown",
  "markdown": {
    "title": "知识库问答",
    "text": "### 🤖 李四 的答案\n\n..."
  }
}
```

---

## 三、状态字段约定（StateMachine 共享）

LangGraph state 的所有字段，Java 端 Map<String,Object> 与 Python 端 TypedDict 完全对齐：

| 字段 | Java 类型 | Python 类型 | 含义 |
|------|-----------|-------------|------|
| `userId` | `Long` | `int` | 用户 ID |
| `userName` | `String` | `str` | 用户姓名（可选） |
| `query` | `String` | `str` | 原始问题 |
| `intent` | `String` | `str` | 意图分类结果 |
| `permissionDocCount` | `Integer` | `int` | 权限过滤后可见文档数 |
| `retrievedDocs` | `List<Map>` | `List[Dict]` | 检索结果 |
| `gradedDocs` | `List<Map>` | `List[Dict]` | Grader 评分后 |
| `avgRelevanceScore` | `Double` | `float` | 平均相关性 |
| `rewriteCount` | `Integer` | `int` | 改写次数 |
| `maxRewrite` | `Integer` | `int` | 最大改写次数 |
| `needsHumanReview` | `Boolean` | `bool` | 是否转人工 |
| `humanReviewApproved` | `Boolean` | `bool` | 人工是否通过 |
| `humanReviewResult` | `String` | `str` | approved/rejected/timeout |
| `humanReviewApprover` | `String` | `str` | 审批人 |
| `answer` | `String` | `str` | 最终答案 |
| `citedDocIds` | `List<Long>` | `List[int]` | 引用文档 |
| `auditId` | `Long` | `int` | 审计日志 ID |
| `durationMs` | `Long` | `int` | 总耗时（ms） |
| `startTime` | `Long` | `float` | 开始时间戳 |
| `errorMsg` | `String` | `str` | 错误信息 |

---

## 四、Redis Key 约定（双端共享）

| Key 模式 | 类型 | TTL | 用途 |
|----------|------|-----|------|
| `kb:embedding:{md5}` | String (JSON) | 30d | Embedding 缓存 |
| `kb:permission:{userId}` | String (JSON) | 10min | 用户权限缓存 |
| `kb:review:pending:{reviewId}` | String (JSON) | 2h | 待审批详情 |
| Pub channel: `kb:review:notify` | Pub/Sub | - | 审批通知（发到审批群） |
| Pub channel: `kb:review:decision:{reviewId}` | Pub/Sub | - | 单审批决策 |

---

## 五、错误码 / 状态码

| 场景 | HTTP | 业务 code | message |
|------|------|-----------|---------|
| query 为空 | 400 | `KB_QUERY_EMPTY` | query 不能为空 |
| 权限不足 | 403 | `KB_PERMISSION_DENIED` | 无权访问该文档 |
| LLM 调用失败 | 500 | `KB_LLM_ERROR` | LLM 调用失败: {reason} |
| ES / Milvus 不可达 | 503 | `KB_DEPS_UNAVAILABLE` | 检索服务暂不可用 |
| 审批超时 | 200 | `KB_REVIEW_TIMEOUT` | timeout（自动放行） |
| 签名校验失败 | 401 | `KB_SIGN_INVALID` | 签名校验失败 |

---

## 六、配置项（Nacos 配置中心 + application.yml + env）

| Key | 默认值 | 说明 |
|-----|--------|------|
| `kb.dingtalk.app-secret` | - | 钉钉机器人密钥 |
| `kb.feishu.app-id` | - | 飞书 App ID |
| `kb.feishu.app-secret` | - | 飞书 App Secret |
| `kb.confluence.base-url` | - | Confluence 站点 URL |
| `kb.confluence.email` | - | Confluence 邮箱 |
| `kb.confluence.api-token` | - | Confluence API Token |
| `kb.sharepoint.tenant-id` | - | SharePoint 租户 ID |
| `kb.sharepoint.client-id` | - | OAuth Client ID |
| `kb.sharepoint.client-secret` | - | OAuth Client Secret |
| `kb.sharepoint.site-id` | - | SharePoint 站点 ID |
| `kb.file-server.root-path` | `/data/kb-docs` | 文件服务器根目录 |
| `kb.permission.cache-ttl-minutes` | 10 | 权限缓存 TTL |
| `kb.retriever.top-k` | 20 | 召回 Top-K |
| `kb.retriever.bm25-weight` | 0.4 | BM25 融合权重 |
| `kb.retriever.vector-weight` | 0.6 | 向量融合权重 |
| `kb.grader.threshold-high` | 0.7 | 高相关性阈值（≥直入 Writer） |
| `kb.grader.threshold-low` | 0.3 | 低相关性阈值（<改写） |
| `kb.rewrite.max-count` | 3 | 最大改写次数 |
| `kb.review.timeout-seconds` | 300 | 审批超时秒数 |
| `kb.review.approval-chat-id` | - | 审批群 ID |
| `audit.es.url` | `http://127.0.0.1:9200` | ES 地址 |
| `audit.es.index` | `kb_audit_log` | 审计索引 |
| `audit.es.enabled` | true | 是否写 ES |

---

## 七、LangGraph 节点调用约定

| 节点 | 输入（来自 state） | 输出（写入 state） | 备注 |
|------|--------------------|-------------------|------|
| RouterNode | userId, query | intent | LLM 分类 |
| PermissionNode | userId | permissionDocCount, permissionFilter | 调 operating-center |
| RetrieverNode | query, permissionFilter | retrievedDocs | BM25+向量+Rerank+RRF |
| GraderNode | retrievedDocs, query | gradedDocs, avgRelevanceScore | LLM-as-Judge |
| RewriteNode | query, rewriteCount | query（新）, rewriteCount+1 | 最多 3 次 |
| HumanReviewNode | query, gradedDocs | humanReviewApproved, humanReviewResult | Redis Pub/Sub |
| WriterNode | query, gradedDocs, permissionFilter | answer, citedDocIds | LLM 生成 |
| AuditNode | 全 state | auditId | MySQL+ES 双写 |

---

## 八、Python 端 vs Java 端关键差异

| 维度 | Python | Java |
|------|--------|------|
| LLM SDK | `langchain-openai` (OpenAI 兼容) | `spring-ai-alibaba-starter-dashscope` |
| Embedding SDK | `httpx` 直调 DashScope | `spring-ai` EmbeddingModel |
| 图引擎 | `langgraph` | `spring-ai-alibaba-graph` |
| 状态持久化 | `MemorySaver` (dev) / `RedisSaver` (prod) | `MemorySaver` (dev) / `RedisSaver` (prod) |
| HTTP 框架 | `FastAPI` | `Spring Boot Web` |
| ORM | `aiomysql` / `SQLAlchemy` | `MyBatis-Plus` |
| IM Bot SDK | `alibabacloud-dingtalk` | `dingtalk-stream-sdk-java` |

---

## 九、部署架构

```
┌────────────────────────────────────────────────────────────┐
│  飞书/钉钉 Bot                                              │
└────────────┬──────────────────────────────────┬─────────────┘
             ▼                                   ▼
   ┌──────────────────┐              ┌──────────────────────┐
   │ Python LangGraph │  ◄─HTTP─►    │ Java Spring AI Graph │
   │ :18091           │              │ :18090               │
   └──────────────────┘              └──────────┬───────────┘
                                                │ Feign
                                                ▼
                                    ┌──────────────────────┐
                                    │ operating-center     │
                                    │ (RBAC: SysUserClient)│
                                    └──────────────────────┘
                                                │
        ┌───────────────────┬───────────────────┼───────────────┐
        ▼                   ▼                   ▼               ▼
  ┌──────────┐       ┌──────────┐        ┌──────────┐    ┌──────────┐
  │  MySQL   │       │   ES     │        │  Milvus  │    │  Redis   │
  │ audit_log│       │kb_doc_*  │        │  HNSW    │    │  PubSub  │
  └──────────┘       └──────────┘        └──────────┘    └──────────┘
```

---

## 十、版本与变更日志

| 版本 | 日期 | 变更 |
|------|------|------|
| v1.0 | 2026-09-14 | 初版（8 节点 + 2 条件边 + Redis Pub/Sub + MySQL/ES 双写审计） |
