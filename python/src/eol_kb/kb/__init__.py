"""知识库（KB）管理包。

★ v4 新增：完整多知识库系统。
- models: Pydantic 数据模型
- repository: KB + 文档元数据持久化（Redis JSON + 内存 fallback）
- upload_service: 文件上传 → 解析 → 切片 → 嵌入 → 入库
- streaming: token 级 SSE 流式响应
"""