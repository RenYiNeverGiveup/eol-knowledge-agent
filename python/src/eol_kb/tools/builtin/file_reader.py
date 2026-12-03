"""内置工具 · 文件读取（file_reader）。

★ 安全：白名单目录 + 文件大小限制（防止读 /etc/passwd）。
★ 格式：纯文本 / Markdown 直读；二进制文件返回 base64 摘要。
"""
from __future__ import annotations

import base64
import logging
from pathlib import Path
from typing import Any

from eol_kb.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)

# 白名单：允许读取的目录前缀（生产环境配置到 Settings）
_ALLOWED_PREFIXES = ("/tmp/", "/data/", "/workspace/")
_MAX_SIZE_BYTES = 1024 * 1024  # 1MB


def register(registry: ToolRegistry) -> None:
    """注册 file_reader 工具。"""

    async def file_reader(path: str, max_lines: int = 100) -> dict[str, Any]:
        """读取本地文件内容（白名单目录 + 大小限制）。

        Args:
            path: 文件绝对路径（必须在白名单目录内）
            max_lines: 最大返回行数

        Returns:
            {"path": "...", "content": "...", "lines": 100, "encoding": "utf-8"}
        """
        # 安全检查
        if not any(path.startswith(p) for p in _ALLOWED_PREFIXES):
            return {"path": path, "error": f"路径不在白名单内: {_ALLOWED_PREFIXES}"}

        p = Path(path)
        if not p.exists() or not p.is_file():
            return {"path": path, "error": "文件不存在"}

        if p.stat().st_size > _MAX_SIZE_BYTES:
            return {"path": path, "error": f"文件过大（>{_MAX_SIZE_BYTES} bytes）"}

        try:
            content = p.read_text(encoding="utf-8")
            lines = content.splitlines()[:max_lines]
            truncated = len(content.splitlines()) > max_lines
            return {
                "path": path,
                "content": "\n".join(lines),
                "lines": len(lines),
                "truncated": truncated,
                "size_bytes": p.stat().st_size,
            }
        except UnicodeDecodeError:
            # 二进制文件：返回 base64 摘要
            raw = p.read_bytes()
            return {
                "path": path,
                "encoding": "base64",
                "preview": base64.b64encode(raw[:256]).decode("ascii"),
                "size_bytes": len(raw),
            }

    registry.tool()(file_reader)