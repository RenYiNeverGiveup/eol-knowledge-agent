package net.acabridge.kb.graph;

import com.alibaba.cloud.ai.graph.CompiledGraph;
import com.alibaba.cloud.ai.graph.StateGraph;
import com.alibaba.cloud.ai.graph.checkpoint.config.MemorySaverConfig;
import com.alibaba.cloud.ai.graph.checkpoint.savers.MemorySaver;
import lombok.RequiredArgsConstructor;
import net.acabridge.kb.graph.nodes.AuditNode;
import net.acabridge.kb.graph.nodes.PermissionNode;
import net.acabridge.kb.graph.nodes.RetrieverNode;
import net.acabridge.kb.graph.nodes.RouterNode;
import net.acabridge.kb.graph.nodes.WriterNode;
import org.springframework.ai.chat.client.ChatClient;
import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;

import java.util.Map;

/**
 * ★ LangGraph 状态机组装（Spring AI Alibaba Graph）
 *
 * <p>Python 对照（{@code graph/knowledge_graph.py}）：两边 API 95% 同构。
 *
 * <pre>
 *                    START
 *                      ↓
 *              ┌──────────────┐
 *              │  RouterNode    │  意图分类
 *              └──────┬───────┘
 *                     ↓
 *              ┌──────────────┐
 *              │ PermissionNode│  ★ 调 operating-center 拉权限
 *              └──────┬───────┘
 *                     ↓
 *              ┌──────────────┐
 *              │ RetrieverNode │  RAG 三阶段
 *              └──────┬───────┘
 *                     ↓
 *              ┌──────────────┐
 *              │   GraderNode  │  相关性评分
 *              └──────┬───────┘
 *                     ↓
 *           ┌─ Conditional Edge ─┐
 *   score<0.3│        │0.3~0.7   │score≥0.7
 *           ↓        ↓           ↓
 *      Rewrite   HumanReview    Writer
 *           └────────┼───────────┘
 *                    ↓
 *              ┌──────────────┐
 *              │   AuditNode   │
 *              └──────────────┘
 *                     ↓
 *                   END
 * </pre>
 */
@Configuration
@RequiredArgsConstructor
public class KnowledgeGraph {

    public static final String NODE_ROUTER = "router";
    public static final String NODE_PERMISSION = "permission";
    public static final String NODE_RETRIEVER = "retriever";
    public static final String NODE_GRADER = "grader";
    public static final String NODE_REWRITE = "rewrite";
    public static final String NODE_HUMAN_REVIEW = "human_review";
    public static final String NODE_WRITER = "writer";
    public static final String NODE_AUDIT = "audit";
    // ★ v2 Agentic 节点
    public static final String NODE_REACT = "react";
    public static final String NODE_PLANNER = "planner";
    public static final String NODE_EXECUTOR = "executor";
    public static final String NODE_REPLANNER = "replanner";

    private final ChatClient chatClient;
    private final net.acabridge.kb.permission.DocumentFilter documentFilter;
    private final net.acabridge.kb.indexer.HybridRetriever hybridRetriever;
    private final net.acabridge.kb.review.HumanReviewService humanReviewService;
    private final net.acabridge.kb.audit.AuditService auditService;
    private final net.acabridge.kb.tools.ToolRegistry toolRegistry;  // ★ v2
    private final boolean enableAgentic;                              // ★ v2

    /**
     * 编译后的状态机：单例 Bean
     */
    @Bean
    public CompiledGraph knowledgeCompiledGraph() {
        StateGraph graph = new StateGraph(() -> Map.of());

        graph.addNode(NODE_ROUTER, new RouterNode(chatClient));
        graph.addNode(NODE_PERMISSION, new PermissionNode(documentFilter));
        graph.addNode(NODE_RETRIEVER, new RetrieverNode(hybridRetriever));
        graph.addNode(NODE_GRADER, new net.acabridge.kb.graph.nodes.GraderNode(chatClient));
        graph.addNode(NODE_REWRITE, new net.acabridge.kb.graph.nodes.RewriteNode(chatClient));
        graph.addNode(NODE_HUMAN_REVIEW, new net.acabridge.kb.graph.nodes.HumanReviewNode(humanReviewService));
        graph.addNode(NODE_WRITER, new WriterNode(chatClient));
        graph.addNode(NODE_AUDIT, new AuditNode(auditService));

        // ★ v2 Agentic 节点（可选）
        if (enableAgentic && toolRegistry != null) {
            graph.addNode(NODE_REACT, new net.acabridge.kb.graph.nodes.ReactNode(chatClient, toolRegistry, 6, 3));
            graph.addNode(NODE_PLANNER, new net.acabridge.kb.graph.nodes.PlannerNode(chatClient, toolRegistry));
            graph.addNode(NODE_EXECUTOR, new net.acabridge.kb.graph.nodes.ExecutorNode(toolRegistry));
            graph.addNode(NODE_REPLANNER, new net.acabridge.kb.graph.nodes.ReplannerNode(chatClient, 2));
        }

        graph.setEntryPoint(NODE_ROUTER);

        // ★ v2 Router 后 conditional edge
        if (enableAgentic && toolRegistry != null) {
            graph.addConditionalEdges(NODE_ROUTER,
                state -> {
                    String intent = (String) state.value("intent").orElse("chat");
                    String query = (String) state.value("query").orElse("");
                    if ("code".equals(intent)) return NODE_REACT;
                    if (query.contains("帮我") || query.contains("规划") || query.contains("执行")
                        || query.contains("分析") || query.contains("对比")) {
                        if (query.length() > 50
                            && (query.contains("步骤") || query.contains("首先")
                            || query.contains("然后") || query.contains("再"))) {
                            return NODE_PLANNER;
                        }
                        return NODE_REACT;
                    }
                    return NODE_PERMISSION;
                },
                Map.of(
                    NODE_PERMISSION, NODE_PERMISSION,
                    NODE_REACT, NODE_REACT,
                    NODE_PLANNER, NODE_PLANNER
                )
            );
            graph.addEdge(NODE_REACT, NODE_AUDIT);
            graph.addEdge(NODE_PLANNER, NODE_EXECUTOR);
            graph.addConditionalEdges(NODE_EXECUTOR,
                state -> Boolean.TRUE.equals(state.value("planExhausted").orElse(false))
                    || !((String) state.value("planError").orElse("")).isEmpty()
                        ? NODE_WRITER : NODE_REPLANNER,
                Map.of(NODE_WRITER, NODE_WRITER, NODE_REPLANNER, NODE_REPLANNER)
            );
            graph.addConditionalEdges(NODE_REPLANNER,
                state -> NODE_EXECUTOR,
                Map.of(NODE_EXECUTOR, NODE_EXECUTOR)
            );
        } else {
            graph.addEdge(NODE_ROUTER, NODE_PERMISSION);
        }

        graph.addEdge(NODE_PERMISSION, NODE_RETRIEVER);
        graph.addEdge(NODE_RETRIEVER, NODE_GRADER);

        // ★ 条件边：根据 avg_relevance_score 决定下一步
        graph.addConditionalEdges(NODE_GRADER,
            state -> {
                Double score = ((Number) state.value("avgRelevanceScore").orElse(0.0)).doubleValue();
                if (score < 0.3) return NODE_REWRITE;
                if (score < 0.7) return NODE_HUMAN_REVIEW;
                return NODE_WRITER;
            },
            Map.of(
                NODE_REWRITE, NODE_REWRITE,
                NODE_HUMAN_REVIEW, NODE_HUMAN_REVIEW,
                NODE_WRITER, NODE_WRITER
            )
        );

        // Rewrite 后回到 Retriever 重试
        graph.addEdge(NODE_REWRITE, NODE_RETRIEVER);

        // ★ HumanReview 决策路由：approved → Writer，rejected → Rewrite 重试
        graph.addConditionalEdges(NODE_HUMAN_REVIEW,
            state -> {
                Boolean approved = (Boolean) state.value("humanReviewApproved").orElse(false);
                Integer rewriteCount = ((Number) state.value("rewriteCount").orElse(0)).intValue();
                Integer maxRewrite = ((Number) state.value("maxRewrite").orElse(3)).intValue();
                if (approved) return NODE_WRITER;
                if (rewriteCount < maxRewrite) return NODE_REWRITE;
                return NODE_WRITER; // 超过最大重试次数仍进入 Writer，由 Writer 给出降级回答
            },
            Map.of(
                NODE_WRITER, NODE_WRITER,
                NODE_REWRITE, NODE_REWRITE
            )
        );

        graph.addEdge(NODE_WRITER, NODE_AUDIT);
        graph.addEdge(NODE_AUDIT, StateGraph.END);

        // 编译 + 内存 Checkpointer（生产用 RedisSaver）
        return graph.compile(new MemorySaverConfig().register(new MemorySaver()));
    }
}