"""Tool 工具包：Function Calling 工具注册与执行。

Java 对照：net.acabridge.kb.tools。
"""
from eol_kb.tools.base import FunctionTool, Tool
from eol_kb.tools.executor import ToolExecutor
from eol_kb.tools.registry import ToolRegistry
from eol_kb.tools.schema_gen import function_schema

__all__ = [
    "Tool",
    "FunctionTool",
    "ToolRegistry",
    "ToolExecutor",
    "function_schema",
]