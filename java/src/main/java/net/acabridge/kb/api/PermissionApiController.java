package net.acabridge.kb.api;

import lombok.Data;
import lombok.RequiredArgsConstructor;
import net.acabridge.common.response.ResponseBody;
import net.acabridge.kb.permission.DocumentFilter;
import net.acabridge.kb.permission.feign.PermissionFacade;
import net.acabridge.operating.vo.UserInfoVo;
import org.springframework.web.bind.annotation.PostMapping;
import org.springframework.web.bind.annotation.RequestBody;
import org.springframework.web.bind.annotation.RequestMapping;
import org.springframework.web.bind.annotation.RestController;

import java.util.List;
import java.util.stream.Collectors;

/**
 * ★ 权限 API：暴露给 Python 端调用（Python 不直接连 operating-center 数据库）
 *
 * <p>调用链路：Python LangGraph PermissionNode → HTTP → 本 Controller → Feign → operating-center
 */
@RestController
@RequestMapping("/internal/kb/permission")
@RequiredArgsConstructor
public class PermissionApiController {

    private final PermissionFacade permissionFacade;
    private final DocumentFilter documentFilter;

    /**
     * 加载用户权限
     *
     * <p>Python 端调用示例：
     * <pre>
     * resp = await client.post(f"{java_base}/internal/kb/permission/load",
     *                          json={"userId": user_id})
     * perm = resp.json()["data"]
     * </pre>
     */
    @PostMapping("/load")
    public ResponseBody<UserPermission> load(@RequestBody PermissionLoadReq req) {
        UserInfoVo userInfo = permissionFacade.loadUserInfo(req.getUserId());
        if (userInfo == null) {
            return ResponseBody.failed("用户不存在");
        }
        return ResponseBody.success(toPermission(userInfo));
    }

    /**
     * 批量加载用户权限（用于权限预热）
     */
    @PostMapping("/loadBatch")
    public ResponseBody<List<UserPermission>> loadBatch(@RequestBody PermissionLoadBatchReq req) {
        List<UserInfoVo> users = permissionFacade.loadUserInfoBatch(req.getUserIds());
        return ResponseBody.success(users.stream()
            .map(this::toPermission)
            .collect(Collectors.toList()));
    }

    /**
     * 失效用户缓存（角色变更时调用）
     */
    @PostMapping("/invalidate")
    public ResponseBody<Void> invalidate(@RequestBody PermissionLoadReq req) {
        documentFilter.invalidateCache(req.getUserId());
        return ResponseBody.success();
    }

    private UserPermission toPermission(UserInfoVo userInfo) {
        UserPermission perm = new UserPermission();
        perm.setUserId(userInfo.getUserId());
        perm.setUserName(userInfo.getUserName());
        perm.setRoleKeys(userInfo.getRoleKeys());
        perm.setPermsList(userInfo.getPermsList());
        perm.setDeptIds(userInfo.getDeptIds());
        return perm;
    }

    @Data
    public static class PermissionLoadReq {
        private Long userId;
    }

    @Data
    public static class PermissionLoadBatchReq {
        private List<Long> userIds;
    }

    @Data
    public static class UserPermission {
        private Long userId;
        private String userName;
        private List<String> roleKeys;
        private List<String> permsList;
        private List<Long> deptIds;
    }
}