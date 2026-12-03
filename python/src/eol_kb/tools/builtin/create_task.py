"""内置工具 · 创建任务（create_task）。

★ 场景：Agent 在规划执行中需要给用户创建待办（mock）。
"""
from __future__ import annotations

import logging
import time
from typing import Any

from eol_kb.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


def register(registry: ToolRegistry, audit_service=None) -> None:
    """注册 create_task 工具。"""

    async def create_task(title: str, due: str = "") -> dict[str, Any]:
        """创建待办任务（mock 实现，生产对接 Jira / 飞书任务 / 钉钉待办）。

        Args:
            title: 任务标题
            due: 截止时间（ISO 8601 格式，可选）

        Returns:
            {"task_id": "TASK-xxx", "title": "...", "due": "..."}
        """
        task_id = f"TASK-{int(time.time() * 1000) % 1000000:06d}"
        logger.info("[create_task] mock create title=%s due=%s", title, due)

        if audit_service is not None:
            try:
                await audit_service.write(
                    {"tool": "create_task", "task_id": task_id, "title": title, "due": due}
                )
            except Exception as e:
                logger.warning("[create_task] 审计失败: %s", e)

        return {
            "task_id": task_id,
            "title": title,
            "due": due or None,
            "status": "open",
            "mock": True,
        }

    registry.tool()(create_task)