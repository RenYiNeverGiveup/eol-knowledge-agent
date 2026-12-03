"""内置工具 · 数学计算（calculator）。

★ 安全：用 ast.parse 求值，禁止任意代码执行（避免 eval 注入）。
★ 精度：返回 float，复杂场景可切换 decimal。

Java 对照：net.acabridge.kb.tools.builtin.CalculatorTool（用 javax.script）。
"""
from __future__ import annotations

import ast
import logging
import math
import operator
from typing import Any

from eol_kb.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)

# 支持的二元运算
_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
_UNARY_OPS = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def _safe_eval(expr: str) -> float:
    """用 AST 解析数学表达式（白名单：数字/加减乘除/括号/函数）。"""
    tree = ast.parse(expr, mode="eval")

    def _eval(node):
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant):
            if not isinstance(node.value, (int, float)):
                raise ValueError(f"非法常量: {node.value!r}")
            return node.value
        if isinstance(node, ast.BinOp):
            op = _BIN_OPS.get(type(node.op))
            if op is None:
                raise ValueError(f"不支持运算符: {type(node.op).__name__}")
            return op(_eval(node.left), _eval(node.right))
        if isinstance(node, ast.UnaryOp):
            op = _UNARY_OPS.get(type(node.op))
            if op is None:
                raise ValueError(f"不支持一元运算符: {type(node.op).__name__}")
            return op(_eval(node.operand))
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name):
                raise ValueError("仅支持函数名调用")
            fn = getattr(math, node.func.id, None)
            if fn is None or not callable(fn):
                raise ValueError(f"未知函数: {node.func.id}")
            return fn(*[_eval(a) for a in node.args])
        raise ValueError(f"非法节点: {type(node).__name__}")

    return float(_eval(tree))


def register(registry: ToolRegistry) -> None:
    """注册 calculator 工具。"""

    async def calculator(expr: str) -> dict[str, Any]:
        """安全计算数学表达式（支持加减乘除/括号/数学函数如 sqrt/log/sin）。

        Args:
            expr: 数学表达式字符串，如 "(365*24) + 100"

        Returns:
            {"expr": "...", "result": 8761.0}
        """
        try:
            result = _safe_eval(expr)
            return {"expr": expr, "result": result}
        except Exception as e:
            return {"expr": expr, "error": str(e)}

    registry.tool()(calculator)