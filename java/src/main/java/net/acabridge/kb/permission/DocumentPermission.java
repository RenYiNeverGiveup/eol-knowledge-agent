package net.acabridge.kb.permission;

import lombok.AllArgsConstructor;
import lombok.Builder;
import lombok.Data;
import lombok.NoArgsConstructor;

import java.util.List;

/**
 * 文档权限元数据
 *
 * <p>同步文档时从源系统（飞书/钉钉/Confluence/SharePoint）抽取，写入向量库 metadata。
 */
@Data
@Builder
@NoArgsConstructor
@AllArgsConstructor
public class DocumentPermission {

    /** 文档唯一 ID */
    private Long docId;

    /** 文档来源（feishu / dingtalk / confluence / sharepoint / file_server） */
    private String source;

    /** 可见部门 ID 列表（含父部门继承） */
    private List<Long> visibleDeptIds;

    /** 安全等级：public / internal / confidential */
    private String securityLevel;

    /** 所需权限标识（confidential 时必填），如 ["hr:policy:view"] */
    private List<String> requiredPerms;

    /** 特定可见用户 ID 列表（白名单） */
    private List<Long> visibleUserIds;
}