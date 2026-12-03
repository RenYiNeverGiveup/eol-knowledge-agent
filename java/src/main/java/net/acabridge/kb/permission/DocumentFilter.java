package net.acabridge.kb.permission;

import com.alibaba.fastjson2.JSON;
import lombok.RequiredArgsConstructor;
import lombok.extern.slf4j.Slf4j;
import net.acabridge.common.response.ResponseBody;
import net.acabridge.kb.permission.feign.PermissionFacade;
import net.acabridge.operating.vo.UserInfoVo;
import org.redisson.api.RBucket;
import org.redisson.api.RedissonClient;
import org.springframework.stereotype.Component;

import java.time.Duration;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;

/**
 * ★ 文档权限过滤器：在 RAG 召回后、LLM 生成前剔除用户不可见文档
 *
 * <p>权限判定 3 档（与 operating-center 的 RBAC 模型对齐）：
 * <ul>
 *   <li><b>public</b>：所有人都可见</li>
 *   <li><b>internal</b>：用户部门与文档可见部门有交集即可见（含父部门继承）</li>
 *   <li><b>confidential</b>：用户 perms 必须包含 requiredPerms 之一，或拥有通配权限 <code>*:*:*</code></li>
 * </ul>
 */
@Slf4j
@Component
@RequiredArgsConstructor
public class DocumentFilter {

    private final PermissionFacade permissionFacade;
    private final RedissonClient redissonClient;

    private static final String CACHE_KEY_PERMS = "kb:user:perms:";
    private static final Duration CACHE_TTL = Duration.ofMinutes(10);

    /**
     * 在向量召回后过滤掉用户不可见文档
     *
     * @param userId    当前用户 ID
     * @param retrieved RAG 召回的文档列表（每项含 docId / score / permission / content）
     * @return 过滤后用户有权查看的文档
     */
    public List<Map<String, Object>> filter(Long userId, List<Map<String, Object>> retrieved) {
        if (retrieved == null || retrieved.isEmpty()) {
            return List.of();
        }

        UserInfoVo userInfo = loadUserInfoWithCache(userId);
        if (userInfo == null) {
            log.warn("[DocumentFilter] 用户不存在或权限加载失败 userId={}, 走宽松策略（仅剔机密）", userId);
            return retrieved.stream()
                .filter(doc -> !"confidential".equals(getSecurityLevel(doc)))
                .collect(Collectors.toList());
        }

        Set<Long> userDeptIds = new HashSet<>(userInfo.getDeptIds() == null ? List.of() : userInfo.getDeptIds());
        List<String> userPerms = userInfo.getPermsList() == null ? List.of() : userInfo.getPermsList();
        boolean hasWildcardPerm = userPerms.contains("*:*:*");

        List<Map<String, Object>> visible = retrieved.stream()
            .filter(doc -> isVisible(userDeptIds, userPerms, hasWildcardPerm, doc))
            .collect(Collectors.toList());

        log.debug("[DocumentFilter] userId={} 召回 {} 篇，过滤后 {} 篇", userId, retrieved.size(), visible.size());
        return visible;
    }

    private boolean isVisible(Set<Long> userDeptIds, List<String> userPerms, boolean hasWildcardPerm,
                              Map<String, Object> doc) {
        String securityLevel = getSecurityLevel(doc);

        // 1. 公开文档
        if ("public".equals(securityLevel)) {
            return true;
        }

        // 2. 机密文档：用户 perms 必须包含所需权限
        if ("confidential".equals(securityLevel)) {
            if (hasWildcardPerm) return true;
            @SuppressWarnings("unchecked")
            List<String> requiredPerms = (List<String>) doc.get("requiredPerms");
            if (requiredPerms == null || requiredPerms.isEmpty()) {
                return false;
            }
            return requiredPerms.stream().anyMatch(userPerms::contains);
        }

        // 3. 内部文档：用户部门与可见部门有交集
        @SuppressWarnings("unchecked")
        List<Long> visibleDeptIds = (List<Long>) doc.get("visibleDeptIds");
        if (visibleDeptIds == null || visibleDeptIds.isEmpty()) {
            return false;
        }
        Set<Long> visibleDeptSet = new HashSet<>(visibleDeptIds);
        return userDeptIds.stream().anyMatch(visibleDeptSet::contains);
    }

    private String getSecurityLevel(Map<String, Object> doc) {
        Object perm = doc.get("permission");
        if (perm instanceof Map) {
            Object level = ((Map<?, ?>) perm).get("securityLevel");
            return level == null ? "internal" : level.toString();
        }
        return "internal";
    }

    /**
     * 从 Redis 缓存加载用户权限；缓存未命中时调 Feign 拉取
     */
    private UserInfoVo loadUserInfoWithCache(Long userId) {
        String cacheKey = CACHE_KEY_PERMS + userId;
        RBucket<String> bucket = redissonClient.getBucket(cacheKey);

        String cached = bucket.get();
        if (cached != null) {
            return JSON.parseObject(cached, UserInfoVo.class);
        }

        UserInfoVo userInfo = permissionFacade.loadUserInfo(userId);
        if (userInfo != null) {
            bucket.set(JSON.toJSONString(userInfo), CACHE_TTL);
        }
        return userInfo;
    }

    /**
     * 主动失效缓存（用户角色变更、组织架构调整时调用）
     */
    public void invalidateCache(Long userId) {
        redissonClient.getBucket(CACHE_KEY_PERMS + userId).delete();
    }
}