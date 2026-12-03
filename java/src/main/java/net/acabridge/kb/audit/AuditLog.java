package net.acabridge.kb.audit;

import com.baomidou.mybatisplus.annotation.IdType;
import com.baomidou.mybatisplus.annotation.TableField;
import com.baomidou.mybatisplus.annotation.TableId;
import com.baomidou.mybatisplus.annotation.TableName;
import lombok.Data;

import java.time.LocalDateTime;

/**
 * 知识库问答审计日志 PO
 *
 * <p>表：kb_audit_log（DDL 见 {@code sql/kb_audit_log.sql}）
 */
@Data
@TableName("kb_audit_log")
public class AuditLog {

    @TableId(type = IdType.AUTO)
    private Long id;

    /** 发起用户 ID（钉钉/飞书/Web 端登录用户） */
    @TableField("user_id")
    private Long userId;

    /** 用户姓名/昵称（冗余存储，便于审计展示） */
    @TableField("user_name")
    private String userName;

    /** 入口类型：dingtalk / feishu / web / api */
    @TableField("source")
    private String source;

    /** 用户原始问题 */
    @TableField("query")
    private String query;

    /** LLM 意图分类结果 */
    @TableField("intent")
    private String intent;

    /** 平均相关性评分（Grader 阶段） */
    @TableField("relevance_score")
    private Double relevanceScore;

    /** 引用文档 ID 列表（JSON 数组字符串） */
    @TableField("cited_doc_ids")
    private String citedDocIds;

    /** 生成的最终答案 */
    @TableField("answer")
    private String answer;

    /** 是否触发了人工审批 */
    @TableField("human_review")
    private Boolean humanReview;

    /** 人工审批结果：approved / rejected / timeout */
    @TableField("human_review_result")
    private String humanReviewResult;

    /** 审批人（昵称） */
    @TableField("human_review_approver")
    private String humanReviewApprover;

    /** Query 改写次数 */
    @TableField("rewrite_count")
    private Integer rewriteCount;

    /** 总耗时（毫秒） */
    @TableField("duration_ms")
    private Long durationMs;

    /** 错误信息（异常时填充） */
    @TableField("error_msg")
    private String errorMsg;

    /** 权限校验通过的可见文档数 */
    @TableField("permission_doc_count")
    private Integer permissionDocCount;

    /** 创建时间 */
    @TableField("create_time")
    private LocalDateTime createTime;
}
