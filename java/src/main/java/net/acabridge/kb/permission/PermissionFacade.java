package net.acabridge.kb.permission.feign;

import net.acabridge.common.response.ResponseBody;
import net.acabridge.operating.api.feign.SysUserClient;
import net.acabridge.operating.api.feign.SysUserRoleClient;
import net.acabridge.operating.vo.UserInfoVo;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.stereotype.Component;

import java.util.List;

/**
 * 权限门面：从 operating-center 拉用户权限信息
 *
 * <p>本类<b>不重新定义 Feign Client</b>，而是直接复用 operating-center-api 模块已经暴露的
 * {@link SysUserClient} 和 {@link SysUserRoleClient}。
 *
 * <p>对应源文件：
 * <ul>
 *   <li>operating-center/operating-center-api/src/main/java/net/acabridge/operating/api/feign/SysUserClient.java</li>
 *   <li>operating-center/operating-center-api/src/main/java/net/acabridge/operating/api/feign/SysUserRoleClient.java</li>
 * </ul>
 *
 * <p>接入方式（pom.xml 已依赖 operating-center-api）：
 * <pre>
 * &#64;Autowired
 * private SysUserClient sysUserClient;
 *
 * ResponseBody&lt;UserInfoVo&gt; resp = sysUserClient.getUserInfo(userId);
 * UserInfoVo userInfo = resp.getData();
 * </pre>
 *
 * <p>服务名：operating-center-service（需在 Nacos 注册）
 */
@Component
public class PermissionFacade {

    @Autowired
    private SysUserClient sysUserClient;

    @Autowired
    private SysUserRoleClient sysUserRoleClient;

    /**
     * 加载用户完整权限信息（含 permsList / roleKeys / deptIds）
     *
     * @param userId 用户 ID
     * @return 用户信息；null 表示用户不存在
     */
    public UserInfoVo loadUserInfo(Long userId) {
        ResponseBody<UserInfoVo> resp = sysUserClient.getUserInfo(userId);
        if (resp == null || !resp.getIsSuccess()) {
            return null;
        }
        return resp.getData();
    }

    /**
     * 批量加载用户信息（用于权限预热缓存）
     */
    public List<UserInfoVo> loadUserInfoBatch(List<Long> userIds) {
        ResponseBody<List<UserInfoVo>> resp = sysUserClient.getUserByIds(userIds);
        if (resp == null || !resp.getIsSuccess()) {
            return List.of();
        }
        return resp.getData();
    }

    /**
     * 角色判定（如 isSeller / isSystemManager）
     */
    public Boolean isSeller(Long userId) {
        ResponseBody<Boolean> resp = sysUserRoleClient.isSeller(userId);
        return resp != null && resp.getIsSuccess() && Boolean.TRUE.equals(resp.getData());
    }
}