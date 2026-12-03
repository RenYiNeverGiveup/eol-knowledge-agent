-- =====================================================
-- 知识库 Agent · 审计日志表
-- =====================================================
-- 表：kb_audit_log
-- 用途：记录每次问答的完整审计信息（用户/问题/答案/审批/耗时/错误）
-- 索引：
--   idx_user_time (user_id, create_time DESC) - 用户历史问答
--   idx_intent_time (intent, create_time DESC) - 按意图统计
--   idx_create_time (create_time) - 按时间范围清理
--   idx_human_review (human_review, human_review_result) - 人工审批复核

CREATE TABLE IF NOT EXISTS kb_audit_log (
    id                       BIGINT          NOT NULL AUTO_INCREMENT COMMENT '主键',
    user_id                  BIGINT          NOT NULL DEFAULT 0     COMMENT '用户 ID',
    user_name                VARCHAR(64)     DEFAULT NULL            COMMENT '用户姓名/昵称',
    source                   VARCHAR(32)     NOT NULL DEFAULT 'web'  COMMENT '入口：dingtalk/feishu/web/api',
    query                    TEXT            COMMENT '用户原始问题',
    intent                   VARCHAR(32)     DEFAULT NULL            COMMENT '意图分类：hr/it/product/code/chat',
    relevance_score          DECIMAL(5,4)    DEFAULT NULL            COMMENT '平均相关性评分 0-1',
    cited_doc_ids            VARCHAR(2048)   DEFAULT NULL            COMMENT '引用文档 ID 列表 JSON',
    answer                   MEDIUMTEXT      COMMENT '生成的答案',
    human_review             TINYINT(1)      NOT NULL DEFAULT 0     COMMENT '是否触发人工审批 0/1',
    human_review_result      VARCHAR(32)     DEFAULT NULL            COMMENT '审批结果 approved/rejected/timeout',
    human_review_approver    VARCHAR(64)     DEFAULT NULL            COMMENT '审批人',
    rewrite_count            INT             NOT NULL DEFAULT 0     COMMENT 'Query 改写次数',
    duration_ms              BIGINT          NOT NULL DEFAULT 0     COMMENT '总耗时（毫秒）',
    error_msg                VARCHAR(2048)   DEFAULT NULL            COMMENT '错误信息',
    permission_doc_count     INT             DEFAULT NULL            COMMENT '权限校验通过文档数',
    create_time              DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',

    PRIMARY KEY (id),
    KEY idx_user_time (user_id, create_time),
    KEY idx_intent_time (intent, create_time),
    KEY idx_create_time (create_time),
    KEY idx_human_review (human_review, human_review_result)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='知识库问答审计日志';

-- ES 索引模板（手工建索引或 Kibana 创建）
-- PUT /kb_audit_log
-- {
--   "settings": { "number_of_shards": 3, "number_of_replicas": 1 },
--   "mappings": {
--     "properties": {
--       "id": { "type": "long" },
--       "userId": { "type": "long" },
--       "userName": { "type": "keyword" },
--       "source": { "type": "keyword" },
--       "query": { "type": "text", "analyzer": "ik_max_word" },
--       "intent": { "type": "keyword" },
--       "relevanceScore": { "type": "float" },
--       "citedDocIds": { "type": "keyword" },
--       "answer": { "type": "text", "analyzer": "ik_max_word" },
--       "humanReview": { "type": "boolean" },
--       "humanReviewResult": { "type": "keyword" },
--       "humanReviewApprover": { "type": "keyword" },
--       "rewriteCount": { "type": "integer" },
--       "durationMs": { "type": "long" },
--       "permissionDocCount": { "type": "integer" },
--       "createTime": { "type": "date" }
--     }
--   }
-- }
