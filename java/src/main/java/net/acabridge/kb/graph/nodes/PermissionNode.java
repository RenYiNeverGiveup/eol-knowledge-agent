package net.acabridge.kb.graph.nodes;

import com.alibaba.cloud.ai.graph.action.AsyncNodeAction;
import com.alibaba.cloud.ai.graph.OverAllState;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import net.acabridge.kb.permission.DocumentFilter;
import net.acabridge.operating.vo.UserInfoVo;

import java.util.List;
import java.util.Map;
import java.util.concurrent.CompletableFuture;

/**
 * Permission 节点 · ★ 权限过滤（核心差异化）
 *
 * <p>职责：从 operating-center 拉用户权限（复用 {@link DocumentFilter}），过滤 RAG 召回结果。
 *
 * <p>Python 对照（{@code graph/nodes/permission.py}）：
 * <pre>
 * async def __call__(self, state):
 *     user_perm = await self.op_center.load_user_permission(state["user_id"])
 *     filtered = filter_docs(state["retrieved_docs"], user_perm)
 *     return {"user_role_keys": ..., "filtered_docs": filtered}
 * </pre>
 *
 * <p>设计取舍：权限过滤放在 Retriever 之后、Writer 之前。
 * <ul>
 *   <li>不放最前：Router 阶段不需要权限，节省时间</li>
 *   <li>不放最后：避免 LLM 算力浪费，且可能引用到不可见文档</li>
 * </ul>
 */
@Slf4j
@RequiredArgsConstructor
public class PermissionNode implements AsyncNodeAction {

    private final DocumentFilter documentFilter;

    @Override
    public CompletableFuture<Map<String, Object>> apply(OverAllState state) {
        Long userId = ((Number) state.value("userId").orElse(0L)).longValue();
        @SuppressWarnings("unchecked")
        List<Map<String, Object>> retrievedDocs = (List<Map<String, Object>>)
            state.value("retrievedDocs").orElse(List.of());

        return CompletableFuture.supplyAsync(() -> {
            try {
                List<Map<String, Object>> filteredDocs = documentFilter.filter(userId, retrievedDocs);
                log.debug("[PermissionNode] userId={} 召回 {} → 过滤 {} 篇",
                    userId, retrievedDocs.size(), filteredDocs.size());

                return Map.of(
                    "filteredDocs", filteredDocs,
                    "auditLog", List.of(Map.of(
                        "node", "permission",
                        "userId", userId,
                        "beforeCount", retrievedDocs.size(),
                        "afterCount", filteredDocs.size(),
                        "timestamp", System.currentTimeMillis()
                    ))
                );
            } catch (Exception e) {
                log.error("[PermissionNode] 权限过滤异常，走宽松策略", e);
                return Map.of("filteredDocs", retrievedDocs);
            }
        });
    }
}