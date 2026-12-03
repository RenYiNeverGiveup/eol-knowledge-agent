package net.acabridge.kb.graph.nodes;

import com.alibaba.cloud.ai.graph.action.AsyncNodeAction;
import com.alibaba.cloud.ai.graph.OverAllState;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.ai.chat.client.ChatClient;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;
import java.util.stream.Collectors;

/**
 * Writer 节点 · 答案生成
 *
 * <p>职责：基于 gradedDocs 生成最终答案，含 [docId, page] 引用标记。
 *
 * <p>Python 对照（{@code graph/nodes/writer.py}）：同样的 prompt 模板 + citation 标记。
 */
@Slf4j
@RequiredArgsConstructor
public class WriterNode implements AsyncNodeAction {

    private final ChatClient chatClient;

    private static final String PROMPT_TEMPLATE = """
            你是企业内部知识库助手。基于以下文档回答用户问题。

            要求：
            1. 每个事实必须标注来源，格式：[docId=X, page=Y]
            2. 不要编造信息，文档未涉及的内容直接说"未找到相关信息"
            3. 引用文档 ID 用上面文档编号即可

            === 文档 ===
            %s

            === 问题 ===
            %s

            === 答案 ===""";

    @Override
    public CompletableFuture<Map<String, Object>> apply(OverAllState state) {
        String query = (String) state.value("query").orElse("");
        @SuppressWarnings("unchecked")
        List<Map<String, Object>> gradedDocs = (List<Map<String, Object>>)
            state.value("gradedDocs").orElse(List.of());

        if (gradedDocs.isEmpty()) {
            return CompletableFuture.completedFuture(Map.of(
                "answer", "未找到相关信息",
                "citedDocIds", List.of()
            ));
        }

        return CompletableFuture.supplyAsync(() -> {
            try {
                String context = formatDocs(gradedDocs);
                String answer = chatClient.prompt()
                    .user(PROMPT_TEMPLATE.formatted(context, query))
                    .call()
                    .content();

                List<Long> citedDocIds = new ArrayList<>();
                for (Map<String, Object> doc : gradedDocs) {
                    Object docId = doc.get("docId");
                    if (docId != null) {
                        citedDocIds.add(((Number) docId).longValue());
                    }
                }

                log.debug("[WriterNode] answer 长度={}, 引用 {} 篇", answer.length(), citedDocIds.size());
                return Map.of(
                    "answer", answer,
                    "citedDocIds", citedDocIds
                );
            } catch (Exception e) {
                log.error("[WriterNode] 生成失败", e);
                return Map.of("answer", "抱歉，答案生成失败");
            }
        });
    }

    private String formatDocs(List<Map<String, Object>> docs) {
        return docs.stream()
            .map(doc -> {
                Object docId = doc.get("docId");
                Object title = doc.getOrDefault("title", "");
                Object content = doc.getOrDefault("content", "");
                return String.format("[文档 %s] %s\n%s",
                    docId == null ? "?" : docId, title, content);
            })
            .collect(Collectors.joining("\n\n"));
    }
}