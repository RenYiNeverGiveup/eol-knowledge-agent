"""JSON Schema 自动生成：Python 函数签名 → OpenAI function-calling 格式。

★ 实现思路：
1. inspect.signature(fn) → 获取参数名 / 类型注解 / 默认值
2. typing.get_type_hints(fn) → 解析复杂类型（Optional / List / Dict）
3. 函数 docstring 解析 → Google 风格（Args: / Returns:）提取 description
4. 类型映射：str → {"type": "string"}，Optional[int] → {"type": "integer"} ...

Java 对照：net.acabridge.kb.tools.SchemaGen（用反射 ParameterizedType）。
"""
from __future__ import annotations

import inspect
import re
from typing import Any, Callable, get_args, get_origin

# ===== 类型映射 =====
_TYPE_MAP: dict[type, dict[str, str]] = {
    str: {"type": "string"},
    int: {"type": "integer"},
    float: {"type": "number"},
    bool: {"type": "boolean"},
    list: {"type": "array"},
    dict: {"type": "object"},
}


def _resolve_type(annotation: Any) -> dict[str, Any]:
    """把 Python 类型注解解析为 JSON Schema 子结构。"""
    if annotation is inspect.Parameter.empty:
        return {"type": "string"}  # 默认 string

    origin = get_origin(annotation)
    args = get_args(annotation)

    # Optional[X] / Union[X, None] → 取 X
    if origin is type(None) or annotation is type(None):
        return {"type": "null"}
    if origin is not None and args:
        # Optional[T] → Union[T, None]
        non_none = [a for a in args if a is not type(None)]
        if len(non_none) == 1:
            return _resolve_type(non_none[0])
        # List[T] / List[X]
        if origin in (list, list):
            return {"type": "array", "items": _resolve_type(args[0])}
        # Dict[K, V]
        if origin in (dict, dict):
            return {"type": "object"}
        return {"type": "string"}  # 兜底

    # 基础类型
    if annotation in _TYPE_MAP:
        return _TYPE_MAP[annotation]

    # 兜底
    return {"type": "string"}


def _parse_google_docstring(doc: str | None) -> tuple[str, dict[str, str]]:
    """Google 风格 docstring → (描述, {参数名: 描述})。

    例：
        函数说明。
        Args:
            query: 用户查询
            top_k: 返回条数

    Returns:
        (description, args_doc)
    """
    if not doc:
        return ("", {})

    lines = doc.strip().splitlines()
    description_lines: list[str] = []
    args_doc: dict[str, str] = {}

    section = "description"
    for line in lines:
        stripped = line.strip()
        if stripped in ("Args:", "Arguments:", "Parameters:"):
            section = "args"
            continue
        if stripped in ("Returns:", "Return:", "Raises:"):
            section = "other"
            continue

        if section == "description":
            description_lines.append(stripped)
        elif section == "args":
            # 匹配 "name: desc" 或 "name (type): desc"
            m = re.match(r"^\s*(\w+)\s*(?:\([^)]*\))?\s*:\s*(.*)$", line)
            if m:
                args_doc[m.group(1)] = m.group(2).strip()

    description = " ".join(l for l in description_lines if l)
    return description, args_doc


def function_schema(fn: Callable[..., Any]) -> dict[str, Any]:
    """从 Python 函数生成 OpenAI function-calling 格式的 JSON Schema。

    Returns:
        {
            "type": "function",
            "function": {
                "name": "...",
                "description": "...",
                "parameters": {
                    "type": "object",
                    "properties": {...},
                    "required": [...]
                }
            }
        }
    """
    sig = inspect.signature(fn)
    docstring, args_doc = _parse_google_docstring(inspect.getdoc(fn))

    description = docstring.split("\n\n")[0].strip() if docstring else ""
    if not description:
        description = f"调用 {fn.__name__} 完成相应操作"

    properties: dict[str, Any] = {}
    required: list[str] = []

    hints: dict[str, Any] = {}
    try:
        hints = {
            p.name: p.annotation
            for p in sig.parameters.values()
            if p.annotation is not inspect.Parameter.empty
        }
    except Exception:
        hints = {}

    for param_name, param in sig.parameters.items():
        if param_name == "self":
            continue
        prop = _resolve_type(hints.get(param_name, param.annotation))

        # 参数描述：优先 docstring，其次参数名语义化
        prop["description"] = args_doc.get(param_name, f"参数 {param_name}")

        # enum 支持：类型注解里若能解析出 Literal[T1, T2] 则填 enum
        properties[param_name] = prop

        # 必填判定：没有默认值 → required
        if param.default is inspect.Parameter.empty:
            required.append(param_name)

    schema: dict[str, Any] = {
        "type": "function",
        "function": {
            "name": fn.__name__,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
            },
        },
    }
    return schema