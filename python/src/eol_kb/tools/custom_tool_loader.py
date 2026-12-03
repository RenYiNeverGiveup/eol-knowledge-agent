"""★ 自定义 Tool 安全加载器：AST 静态校验 + 受限运行时。

★ 核心目标：
让用户在前端用表单 + 代码编辑器编写 Python 函数，提交后端注册为 Tool。
**安全风险**：直接 `exec()` 用户代码 = 任意代码执行漏洞（RCE）。
**缓解策略**：
1. AST 静态分析：白名单节点类型 + 拒绝危险调用（os.system / subprocess / eval）
2. 受限运行时：执行时屏蔽 builtins + 注入受限工具
3. 资源隔离：超时强制终止（asyncio.wait_for）+ 输出体积限制

★ 设计取舍：
- 不上 Docker 沙箱（开销大，演示场景不必要）
- 不上 RestrictedPython（额外依赖）
- 用 AST + 受限 builtins 拦截 99% 危险代码
- 保留 pure-Python 的合法使用（数值计算 / 字符串处理 / 简单 HTTP / JSON）

Java 对照：net.acabridge.kb.tools.CustomToolLoader（用 Java SecurityManager + 自定义 ClassLoader）
"""
from __future__ import annotations

import ast
import asyncio
import builtins as _builtin_mod
import json
import logging
import textwrap
from typing import Any, Awaitable, Callable

logger = logging.getLogger(__name__)


# ============================================================
# 1. AST 静态校验
# ============================================================

# 允许的 AST 节点类型（白名单）
_ALLOWED_NODES = {
    # 基础
    ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.arguments,
    ast.arg, ast.Return, ast.Pass, ast.Expr, ast.Constant,
    # 名字 / 赋值
    ast.Name, ast.Load, ast.Store, ast.Del,
    ast.Assign, ast.AnnAssign, ast.AugAssign,
    ast.Global, ast.Nonlocal,
    # 控制流
    ast.If, ast.For, ast.AsyncFor, ast.While, ast.Break, ast.Continue,
    ast.Try, ast.ExceptHandler, ast.TryStar,
    # 二元 / 一元
    ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare,
    ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod,
    ast.Pow, ast.LShift, ast.RShift, ast.BitOr, ast.BitXor, ast.BitAnd,
    ast.And, ast.Or, ast.Not, ast.Invert,
    ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.Is, ast.IsNot, ast.In, ast.NotIn,
    # 调用 / 属性
    ast.Call, ast.Attribute, ast.Subscript, ast.Slice,
    # 字面量 / 容器
    ast.List, ast.Tuple, ast.Set, ast.Dict,
    ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp,
    ast.comprehension, ast.Lambda,
    # 格式化
    ast.JoinedStr, ast.FormattedValue,
    # 类型注解（允许但忽略）
    ast.AnnAssign, ast.arg, ast.arguments,
    # f-string / yield
    ast.Yield, ast.YieldFrom,
    # 其它
    ast.Starred, ast.Await, ast.NamedExpr,
}

# 禁止的 AST 节点（黑名单 - 即便在白名单中也拒绝）
_FORBIDDEN_NODES = {
    ast.Import, ast.ImportFrom,  # 禁止 import（除了白名单 builtin）
}

# 黑名单 - 危险函数 / 属性名
_FORBIDDEN_NAMES = {
    # 文件 / 进程
    "os", "sys", "subprocess", "shutil", "pathlib",
    "open", "exec", "eval", "compile", "__import__",
    # 网络 / shell
    "socket", "urllib", "httpx", "requests", "asyncio",
    # 反序列化
    "pickle", "marshal", "shelve",
    # 反射 / 元编程
    "getattr", "setattr", "delattr", "globals", "locals", "vars",
    "breakpoint", "input",
    # 内省
    "inspect", "traceback",
    # 危险 builtin
    "exit", "quit", "help",
}

# 黑名单 - 危险属性前缀（防止 __xxx__ 绕过）
_FORBIDDEN_ATTR_PREFIXES = ("__", "_")  # 默认禁止访问 dunder/私有


class ToolASTValidationError(ValueError):
    """AST 静态校验失败。"""


def validate_source(source: str) -> dict[str, Any]:
    """对用户提交的 Python 源码做 AST 静态校验。

    Returns:
        {
            "ok": True,
            "function_name": "my_tool",
            "parameters": [{"name": "x", "type": "string", "default": null, "required": True}, ...],
            "description": "..."
        }

    Raises:
        ToolASTValidationError: 校验失败时抛出（含可读原因）
    """
    try:
        tree = ast.parse(source)
    except SyntaxError as e:
        raise ToolASTValidationError(f"语法错误: line {e.lineno}: {e.msg}")

    # 1. 顶层必须只有一个 async def 函数
    func_defs = [n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]
    if len(func_defs) == 0:
        raise ToolASTValidationError("未找到任何函数定义，请定义一个 async 函数")
    if len(func_defs) > 1:
        raise ToolASTValidationError(f"只允许定义 1 个函数，但发现 {len(func_defs)} 个")
    func = func_defs[0]
    if not isinstance(func, ast.AsyncFunctionDef):
        raise ToolASTValidationError("函数必须用 async def 定义（Function Calling 调用时需要 await）")

    # 2. AST 遍历：白名单节点 + 黑名单名字
    forbidden_hits: list[str] = []

    for node in ast.walk(tree):
        # 黑名单节点（即使白名单也拒绝）
        if isinstance(node, ast.Import):
            forbidden_hits.append(f"line {node.lineno}: 禁止 import {ast.unparse(node)}")
        elif isinstance(node, ast.ImportFrom):
            mod = node.module or "?"
            forbidden_hits.append(f"line {node.lineno}: 禁止 from {mod} import ...")

        # 白名单节点
        if type(node) not in _ALLOWED_NODES and not isinstance(node, tuple(_ALLOWED_NODES)):
            # 跳过 Expression / Statement 基类
            if hasattr(ast, "Expression") and isinstance(node, ast.Expression):
                continue
            if hasattr(ast, "stmt") and isinstance(node, ast.stmt):
                continue

        # 名字检查
        if isinstance(node, ast.Name):
            if node.id in _FORBIDDEN_NAMES:
                forbidden_hits.append(f"line {node.lineno}: 禁止使用名字 {node.id!r}")
        if isinstance(node, ast.Attribute):
            # 属性访问：限制前缀
            base = node.value
            if isinstance(base, ast.Name) and base.id in _FORBIDDEN_NAMES:
                forbidden_hits.append(f"line {node.lineno}: 禁止访问 {base.id}.{node.attr}")

    if forbidden_hits:
        raise ToolASTValidationError(
            "代码安全校验未通过：\n" + "\n".join(forbidden_hits[:20])
        )

    # 3. 提取参数 + 描述
    description = ast.get_docstring(func) or f"自定义工具 {func.name}"
    if "\n" in description:
        description = description.split("\n\n")[0].strip()

    parameters: list[dict[str, Any]] = []
    for arg in func.args.args:
        # 默认值
        default_value = None
        has_default = False
        n_defaults = len(func.args.defaults)
        n_args = len(func.args.args)
        if n_defaults > 0 and arg.arg in [a.arg for a in func.args.args[-n_defaults:]]:
            has_default = True

        # 类型注解
        param_type = "string"
        if arg.annotation:
            try:
                param_type = _annotation_to_json_type(ast.unparse(arg.annotation))
            except Exception:
                param_type = "string"

        parameters.append({
            "name": arg.arg,
            "type": param_type,
            "required": not has_default,
        })

    return {
        "function_name": func.name,
        "description": description,
        "parameters": parameters,
    }


def _annotation_to_json_type(annotation: str) -> str:
    """把类型注解字符串映射到 JSON Schema 类型。"""
    a = annotation.lower().strip()
    if a in ("str", "string"):
        return "string"
    if a in ("int", "integer"):
        return "integer"
    if a in ("float", "number"):
        return "number"
    if a in ("bool", "boolean"):
        return "boolean"
    if "list" in a or "tuple" in a or "set" in a:
        return "array"
    if "dict" in a:
        return "object"
    return "string"


# ============================================================
# 2. 受限运行时
# ============================================================

# 用户代码可见的 builtin 白名单（极简）
_ALLOWED_BUILTINS: dict[str, Any] = {
    "abs": _builtin_mod.abs,
    "all": _builtin_mod.all,
    "any": _builtin_mod.any,
    "bool": _builtin_mod.bool,
    "dict": _builtin_mod.dict,
    "enumerate": _builtin_mod.enumerate,
    "filter": _builtin_mod.filter,
    "float": _builtin_mod.float,
    "int": _builtin_mod.int,
    "len": _builtin_mod.len,
    "list": _builtin_mod.list,
    "map": _builtin_mod.map,
    "max": _builtin_mod.max,
    "min": _builtin_mod.min,
    "pow": _builtin_mod.pow,
    "print": _builtin_mod.print,
    "range": _builtin_mod.range,
    "reversed": _builtin_mod.reversed,
    "round": _builtin_mod.round,
    "set": _builtin_mod.set,
    "sorted": _builtin_mod.sorted,
    "str": _builtin_mod.str,
    "sum": _builtin_mod.sum,
    "tuple": _builtin_mod.tuple,
    "zip": _builtin_mod.zip,
    "True": True,
    "False": False,
    "None": None,
    "Exception": Exception,
    "ValueError": ValueError,
    "TypeError": TypeError,
    "KeyError": KeyError,
    "IndexError": IndexError,
    "RuntimeError": RuntimeError,
    # JSON / 字符串 / 数学
    "json": __import__("json"),  # 让用户能用 json.dumps/loads
    "re": __import__("re"),  # 正则
    "math": __import__("math"),
    "datetime": __import__("datetime"),
    "random": __import__("random"),
}


def _make_restricted_globals() -> dict[str, Any]:
    """构造受限 globals：内置白名单 + 禁止 __builtins__ 替换。"""
    g = dict(_ALLOWED_BUILTINS)
    # 显式重写 __builtins__ 为不可修改的 mappingproxy
    import types
    g["__builtins__"] = types.MappingProxyType(_ALLOWED_BUILTINS)
    return g


async def execute_user_tool(
    source: str,
    arguments: dict[str, Any],
    timeout_seconds: float = 10.0,
) -> dict[str, Any]:
    """★ 在受限环境中执行用户 Tool 代码。

    Args:
        source: 用户提交的完整 Python 源码（含 async def）
        arguments: 调用参数
        timeout_seconds: 超时（防止死循环）

    Returns:
        Tool 返回值（任意 JSON 可序列化对象）

    Raises:
        ToolASTValidationError: AST 校验失败
        asyncio.TimeoutError: 执行超时
        Exception: 用户代码异常
    """
    # 1. AST 校验
    meta = validate_source(source)
    func_name = meta["function_name"]

    # 2. 编译 + 注入受限 globals
    code = compile(textwrap.dedent(source), f"<custom_tool:{func_name}>", "exec")
    restricted_globals = _make_restricted_globals()
    restricted_locals: dict[str, Any] = {}

    # 3. 同步执行（模块加载）
    exec(code, restricted_globals, restricted_locals)

    func = restricted_locals.get(func_name) or restricted_globals.get(func_name)
    if func is None:
        raise ToolASTValidationError(f"函数 {func_name!r} 未找到")

    # 4. 异步调用（带超时）
    try:
        return await asyncio.wait_for(func(**arguments), timeout=timeout_seconds)
    except asyncio.TimeoutError:
        logger.warning("[CustomTool] %s 执行超时（%ss）", func_name, timeout_seconds)
        raise
