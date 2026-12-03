# 内部知识库 Agent · LangGraph 状态机设计（Python/Java 共享）

> **核心原则**：一份状态机设计文档，Python（langgraph 官方包）和 Java（Spring AI Alibaba Graph）双端同构实现。
> **文档版本**：v1.0 · 2026-09-11 · 任总 + 莫总（莫总助手）

---

## 一、状态机总览

```
                    ┌──────────────┐
                    │   START      │
                    └──────┬───────┘
                           ▼
                ┌────────────────────┐
                │   RouterNode       │  意图分类（hr/it/product/code/chat）
                └──────────┬─────────┘
                           ▼
                ┌────────────────────┐
                │  PermissionNode    │  ★ 调 operating-center 拉用户权限
                │                    │     过滤召回前不可见文档
                └──────────┬─────────┘
                           ▼
                ┌────────────────────┐
                │  RetrieverNode     │  RAG 三阶段（BM25 + 向量 + Reranker）
                └──────────┬─────────┘
                           ▼
                ┌────────────────────┐
                │  GraderNode        │  相关性评分（faithfulness）
                └──────────┬─────────┘
                           ▼
                ┌─────────────────────┐
                │  Conditional Edge   │  avg_score < 0.3  → Rewrite
                │  (avg_score)        │  0.3~0.7          → HumanReview
                │                     │  >= 0.7           → Writer
                └──────┬──────────────┘
        ┌───────────────┼──────────────┐
        ▼               ▼              ▼
┌──────────────┐ ┌──────────────┐ ┌──────────────┐
│ RewriteNode  │ │ HumanReview  │ │ WriterNode   │
│ (query改写)  │ │   Node       │ │ (生成答案)   │
└──────┬───────┘ └──────┬───────┘ └──────┬───────┘
       │                │                │
       └────────────────┴────────────────┘
                          ▼
                ┌────────────────────┐
                │   AuditNode        │  审计日志（谁/时间/问题/答案/权限）
                └──────────┬─────────┘
                           ▼
                    ┌──────────────┐
                    │     END      │
                    └──────────────┘
```

---

## 二、State 状态定义

### 2.1 Python 端（TypedDict）

```python
from typing import TypedDict, Annotated, Optional
import operator

class KnowledgeState(TypedDict):
    # ===== 用户上下文 =====
    user_id: int                                    # 当前用户 ID
    user_role_keys: list[str]                       # 角色权限标识（从 operating-center 拉）
    user_perms: list[str]                           # 用户所有 perms（如 "hr:policy:view"）
    user_dept_ids: list[int]                        # 用户可见部门（含父部门继承）

    # ===== 输入 =====
    query: str                                      # 用户原始问题
    chat_history: list[dict]                        # 多轮对话历史

    # ===== Router 阶段 =====
    intent: str                                     # 意图分类结果（hr/it/product/code/chat）

    # ===== Rewrite 阶段 =====
    rewritten_query: str                            # 改写后的完整 query
    rewrite_count: int                              # 重写次数（防止死循环）

    # ===== 召回阶段 =====
    retrieved_docs: list[dict]                      # 召回文档（含 docId/score/metadata）

    # ===== 权限过滤 =====
    filtered_docs: list[dict]                      # 权限过滤后的文档

    # ===== Grader 阶段 =====
    graded_docs: list[dict]                         # 评分后的文档
    avg_relevance_score: float                      # 平均相关性分数（0-1）

    # ===== Human-in-the-Loop =====
    needs_human_review: bool                        # 是否需要人工确认
    human_review_result: Optional[str]              # 人工确认结果

    # ===== 输出 =====
    answer: str                                     # 最终答案（含引用标记 [docId, page]）
    cited_doc_ids: list[int]                        # 引用的文档 ID

    # ===== 审计 =====
    tool_calls: list[dict]                          # 工具调用记录
    audit_log: Annotated[list[dict], operator.add]  # 审计日志（追加式）
    start_time: float                               # 开始时间戳
```

### 2.2 Java 端（Map<String, Object>）

```java
package net.acabridge.kb.graph;

import java.util.HashMap;
import java.util.List;
import java.util.Map;

/**
 * 状态机共享状态：Python / Java 同构
 * 字段顺序与 Python 端 KnowledgeState 严格对齐
 */
public class KnowledgeState {

    // ===== 用户上下文 =====
    private Long userId;
    private List<String> userRoleKeys;
    private List<String> userPerms;
    private List<Long> userDeptIds;

    // ===== 输入 =====
    private String query;
    private List<Map<String, Object>> chatHistory;

    // ===== Router =====
    private String intent;

    // ===== Rewrite =====
    private String rewrittenQuery;
    private Integer rewriteCount;

    // ===== 召回 =====
    private List<Map<String, Object>> retrievedDocs;

    // ===== 权限过滤 =====
    private List<Map<String, Object>> filteredDocs;

    // ===== Grader =====
    private List<Map<String, Object>> gradedDocs;
    private Double avgRelevanceScore;

    // ===== Human-in-the-Loop =====
    private Boolean needsHumanReview;
    private String humanReviewResult;

    // ===== 输出 =====
    private String answer;
    private List<Long> citedDocIds;

    // ===== 审计 =====
    private List<Map<String, Object>> toolCalls;
    private List<Map<String, Object>> auditLog;
    private Long startTime;

    public Map<String, Object> toMap() {
        Map<String, Object> map = new HashMap<>();
        map.put("userId", userId);
        map.put("userRoleKeys", userRoleKeys);
        map.put("userPerms", userPerms);
        map.put("userDeptIds", userDeptIds);
        map.put("query", query);
        map.put("chatHistory", chatHistory);
        map.put("intent", intent);
        map.put("rewrittenQuery", rewrittenQuery);
        map.put("rewriteCount", rewriteCount);
        map.put("retrievedDocs", retrievedDocs);
        map.put("filteredDocs", filteredDocs);
        map.put("gradedDocs", gradedDocs);
        map.put("avgRelevanceScore", avgRelevanceScore);
        map.put("needsHumanReview", needsHumanReview);
        map.put("humanReviewResult", humanReviewResult);
        map.put("answer", answer);
        map.put("citedDocIds", citedDocIds);
        map.put("toolCalls", toolCalls);
        map.put("auditLog", auditLog);
        map.put("startTime", startTime);
        return map;
    }

    // getters / setters 省略（用 Lombok @Data 即可）
}
```

---

## 三、节点说明（双端同构）

### 3.1 RouterNode · 意图分类

| 维度 | 说明 |
|---|---|
| **职责** | 接收用户 query，调用 LLM 分类为 hr/it/product/code/chat |
| **输入** | state.query |
| **输出** | state.intent |
| **实现方式** | LLM 一次调用，temperature=0 |
| **Python** | `langchain_openai.ChatOpenAI.ainvoke` |
| **Java** | `ChatClient.prompt().call().content()` |

### 3.2 PermissionNode · ★ 权限过滤（核心差异化）

| 维度 | 说明 |
|---|---|
| **职责** | 从 operating-center 拉用户权限，过滤不可见文档 |
| **输入** | state.userId, state.retrievedDocs |
| **输出** | state.userRoleKeys, state.userPerms, state.userDeptIds, state.filteredDocs |
| **Java 端实现** | **直接调 `@FeignClient(name="operating-center-service")` 的 `SysUserClient.getUserInfo(userId)`** |
| **Python 端实现** | **通过 `httpx` 调 Java 端暴露的 `/internal/kb/permission/load` 接口**（Java 端调 Feign 后返回） |
| **为什么必须双端都过 Java Feign？** | 单一权限入口；Python 端不直接连 operating-center 服务（避免数据库直连） |

**权限判定逻辑**：

```java
public boolean isVisible(UserInfoVo userInfo, Document doc) {
    // 1. 公开文档所有人都可见
    if ("public".equals(doc.getSecurityLevel())) return true;

    // 2. 机密文档：用户 perms 包含所需权限
    if ("confidential".equals(doc.getSecurityLevel())) {
        if (userInfo.getPermsList().contains("*:*:*")) return true;
        return doc.getRequiredPerms().stream()
            .anyMatch(userInfo.getPermsList()::contains);
    }

    // 3. 内部文档：用户部门与文档可见部门有交集
    Set<Long> visibleDepts = new HashSet<>(doc.getVisibleDeptIds());
    return userInfo.getDeptIds().stream().anyMatch(visibleDepts::contains);
}
```

### 3.3 RetrieverNode · RAG 三阶段召回

| 维度 | 说明 |
|---|---|
| **职责** | BM25 + 向量 + Reranker 三阶段召回 |
| **输入** | state.rewrittenQuery（或 state.query） |
| **输出** | state.retrievedDocs |
| **召回量** | Top-K = 20（粗排后给 Grader） |
| **Python** | 直接调 `langchain` + `langchain-milvus` |
| **Java** | `MilvusClient.search()` + 自封装 BM25 + Reranker |

### 3.4 GraderNode · 相关性评分

| 维度 | 说明 |
|---|---|
| **职责** | 对召回文档逐个打相关性分（0-1） |
| **输入** | state.filteredDocs |
| **输出** | state.gradedDocs, state.avgRelevanceScore |
| **方法** | LLM-as-Judge（推荐）或规则算法 |
| **重要** | 评分后**剔除 avg_score < 0.3 的文档** |

### 3.5 Conditional Edge · 评分后路由

```python
# Python
graph.add_conditional_edges(
    "grader",
    lambda state: (
        "rewrite" if state["avg_relevance_score"] < 0.3
        else "human_review" if state["avg_relevance_score"] < 0.7
        else "writer"
    ),
    {"rewrite": "rewrite", "human_review": "human_review", "writer": "writer"}
)
```

```java
// Java
graph.addConditionalEdges("grader",
    state -> {
        Double score = (Double) state.value("avg_relevance_score").orElse(0.0);
        if (score < 0.3) return "rewrite";
        if (score < 0.7) return "human_review";
        return "writer";
    },
    Map.of("rewrite", "rewrite", "human_review", "human_review", "writer", "writer")
);
```

### 3.6 RewriteNode · Query 改写

| 维度 | 说明 |
|---|---|
| **职责** | 相关性低时改写 query 重试 |
| **输入** | state.query, state.gradedDocs |
| **输出** | state.rewrittenQuery, state.rewriteCount++ |
| **重试上限** | 最多 3 次（防止死循环） |

### 3.7 HumanReviewNode · 人工确认

| 维度 | 说明 |
|---|---|
| **职责** | 中等相关性问题转人工确认 |
| **触发** | 0.3 ≤ avg_score < 0.7 |
| **实现** | 发钉钉/飞书通知到审批群 → 用户回复确认/拒绝 |
| **LangGraph 集成** | `interrupt_before=["writer"]` 或自定义审批节点 |
| **状态恢复** | Checkpoint 持久化（RedisSaver），支持时间旅行 |

### 3.8 WriterNode · 答案生成

| 维度 | 说明 |
|---|---|
| **职责** | 基于 graded_docs 生成最终回答 |
| **输入** | state.rewrittenQuery, state.gradedDocs |
| **输出** | state.answer（含 [docId, page] 引用标记）, state.citedDocIds |
| **Prompt 模板** | "基于以下文档回答用户问题：\n{docs}\n问题：{query}\n要求：每个事实标注来源" |

### 3.9 AuditNode · 审计日志

| 维度 | 说明 |
|---|---|
| **职责** | 记录全链路日志 |
| **日志内容** | user_id / intent / query / cited_doc_ids / answer / permission_check_result / duration_ms |
| **存储** | MySQL `kb_audit_log` 表 + ES（聚合查询） |
| **作用** | 合规追溯 + 成本核算 + 质量评估 |

---

## 四、Checkpoint 与恢复

| 维度 | Python | Java |
|---|---|---|
| **开发** | `MemorySaver()` | `new MemorySaver()` |
| **生产** | `RedisSaver(redis_url)` | `RedisSaver(redis_url)` |
| **作用** | 时间旅行调试 + 失败重试 + 用户中断续传 | 同 |

---

## 五、错误处理策略

| 节点 | 失败行为 | 重试 | Fallback |
|---|---|---|---|
| Router | 兜底分类为 `chat` | 无 | 直接回答"未理解" |
| Permission | 走宽松权限（仅剔除机密） | 1 次 | 视为 `chat` 意图 |
| Retriever | 返回空结果 | 1 次（换 query 重试） | 进入 Rewrite |
| Grader | 默认 score = 0.5 | 无 | 走 HumanReview |
| Writer | 返回"未找到答案" | 1 次 | 走 HumanReview |
| Audit | 异步重试 3 次 | 指数退避 | 落本地文件兜底 |

---

## 六、与 Operating-Center 集成点

### 6.1 Java 端直接复用 Feign

```java
@FeignClient(name = "operating-center-service", path = "/user")
public interface SysUserClient {
    @PostMapping("/getUserInfo")
    ResponseBody<UserInfoVo> getUserInfo(@RequestParam("userId") Long userId);

    @PostMapping("/getUserDeptIds")
    ResponseBody<List<Long>> getUserDeptIds(@RequestParam("userId") Long userId);
}

@FeignClient(name = "operating-center-service", path = "/sys-user-role")
public interface SysUserRoleClient {
    @PostMapping("/isSeller")
    ResponseBody<Boolean> isSeller(@RequestParam("userId") Long userId);
}
```

### 6.2 Python 端通过 HTTP 调 Java 暴露的内部接口

```python
# Java 端 Controller
@RestController
@RequestMapping("/internal/kb/permission")
public class PermissionApiController {
    @PostMapping("/load")
    public ResponseBody<UserPermission> load(@RequestBody PermissionLoadReq req) {
        UserInfoVo userInfo = sysUserClient.getUserInfo(req.getUserId()).getData();
        return ResponseBody.success(toPermission(userInfo));
    }
}

# Python 端 Client
class OperatingCenterClient:
    async def load_user_permission(self, user_id: int) -> dict:
        resp = await self.client.post(
            f"{self.java_base_url}/internal/kb/permission/load",
            json={"userId": user_id}
        )
        return resp.json()
```

**关键约束**：Python 端**不允许直接连 operating-center 数据库**，所有权限调用都过 Java Feign，保证单一入口。

---

## 七、性能基线（参考值，待真实压测后调整）

| 指标 | 目标 | 实测 |
|---|---|---|
| 单查询 P50 延迟 | < 2s | 待测 |
| 单查询 P95 延迟 | < 5s | 待测 |
| 单查询 P99 延迟 | < 10s | 待测 |
| 并发能力（单实例）| ≥ 50 QPS | 待测 |
| Embedding 缓存命中率 | ≥ 70% | 待测 |
| 权限过滤性能损耗 | < 5% | 待测 |
| 召回准确率（Faithfulness） | ≥ 90% | 待测 |
| 单查询 Token 消耗 | < 5k | 待测 |
| 单查询成本 | < ¥0.05 | 待测 |

---

## 八、版本演进路线

| 版本 | 内容 | 状态 |
|---|---|---|
| v0.1 | Python 端单文档源（飞书）+ Router + RAG + Writer | 规划中 |
| v0.2 | Java 端同构状态机 + operating-center 权限集成 | 规划中 |
| v0.3 | 4 文档源适配器（飞书/钉钉/Confluence/SharePoint）+ Webhook 增量 | 规划中 |
| v0.4 | 钉钉/飞书机器人 + MCP Server | 规划中 |
| v0.5 | Human-in-the-Loop + 评估体系 + 成本治理 | 规划中 |
| v1.0 | 完整生产级（多轮对话 + 表单引导 + 主动推送 + 审计 + 监控） | 规划中 |