"""内置工具 · 发送邮件（send_email）。

★ 实现：mock（不真正发邮件，生产环境可对接 SMTP / 钉钉 / 飞书）。
★ 审计：记录到 AuditService（Tool 调用可追溯）。
"""
from __future__ import annotations

import logging
import time
from typing import Any

from eol_kb.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


def register(registry: ToolRegistry, audit_service=None) -> None:
    """注册 send_email 工具。"""

    async def send_email(to: str, subject: str, body: str) -> dict[str, Any]:
        """发送邮件（mock 实现，生产对接 SMTP 服务）。

        Args:
            to: 收件人邮箱
            subject: 邮件主题
            body: 邮件正文

        Returns:
            {"ok": True, "message_id": "...", "ts": "..."}
        """
        message_id = f"msg-{int(time.time() * 1000)}"
        logger.info("[send_email] mock send to=%s subject=%s body_len=%d", to, subject, len(body))

        # 审计记录
        if audit_service is not None:
            try:
                await audit_service.write(
                    {
                        "tool": "send_email",
                        "to": to,
                        "subject": subject,
                        "message_id": message_id,
                    }
                )
            except Exception as e:
                logger.warning("[send_email] 审计失败: %s", e)

        return {
            "ok": True,
            "to": to,
            "subject": subject,
            "message_id": message_id,
            "ts": int(time.time()),
            "mock": True,
        }

    registry.tool()(send_email)