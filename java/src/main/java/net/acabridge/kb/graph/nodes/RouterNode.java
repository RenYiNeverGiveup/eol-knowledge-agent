package net.acabridge.kb.graph.nodes;

import com.alibaba.cloud.ai.graph.action.AsyncNodeAction;
import com.alibaba.cloud.ai.graph.OverAllState;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import org.springframework.ai.chat.client.ChatClient;

import java.util.Map;
import java.util.concurrent.CompletableFuture;

/**
 * Router 节点 · 意图分类
 *
 * <p>职责：接收用户 query，调用 LLM 分类为 hr / it / product / code / chat。
 *
 * <p>Python 对照（{@code graph/nodes/router.py}）：
 * <pre>
 * async def __call__(self, state): ...
 *     intent = await self.llm.ainvoke([HumanMessage(content=prompt)])
 *     return {"intent": intent}
 * </pre>
 */
@Slf4j
@RequiredArgsConstructor
public class RouterNode implements AsyncNodeAction {

    private final ChatClient chatClient;

    private static final String PROMPT_TEMPLATE = """
            你是意图分类器。判断用户问题属于哪个类别（只返回类别名，不加标点）：
            - hr（人事/制度/请假/报销/薪资）
            - it（IT支持/账号/权限/设备）
            - product（产品/功能/使用）
            - code（代码/API/技术）
            - chat（闲聊/其他）

            用户问题：%s

            类别：""";

    @Override
    public CompletableFuture<Map<String, Object>> apply(OverAllState state) {
        String query = (String) state.value("query").orElse("");
        return CompletableFuture.supplyAsync(() -> {
            try {
                String intent = chatClient.prompt()
                    .user(PROMPT_TEMPLATE.formatted(query))
                    .call()
                    .content()
                    .trim()
                    .toLowerCase();

                if (!intent.matches("hr|it|product|code|chat")) {
                    intent = "chat";
                }
                log.debug("[RouterNode] query='{}' -> intent={}", query, intent);
                return Map.of("intent", intent);
            } catch (Exception e) {
                log.error("[RouterNode] 分类失败，降级为 chat", e);
                return Map.of("intent", "chat");
            }
        });
    }
}