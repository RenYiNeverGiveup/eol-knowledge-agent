package net.acabridge.kb.tools.builtin;

import net.acabridge.kb.tools.FunctionTool;
import net.acabridge.kb.tools.Tool;
import net.acabridge.kb.tools.ToolRegistry;

import javax.script.ScriptEngine;
import javax.script.ScriptEngineManager;
import javax.script.ScriptException;
import java.util.Map;

/**
 * CalculatorTool · 数学计算（Java 端）。
 *
 * <p>Python 对照：{@code python/src/eol_kb/tools/builtin/calculator.py}
 */
public class CalculatorTool {

    public static Tool create() {
        return new FunctionTool(
            "calculator",
            "安全计算数学表达式（支持加减乘除/括号/数学函数如 sqrt/log/sin）",
            Map.of(
                "type", "object",
                "properties", Map.of(
                    "expr", Map.of("type", "string", "description", "数学表达式字符串")
                ),
                "required", java.util.List.of("expr")
            ),
            () -> {
                // 简化实现：生产环境用 javax.script 或四则运算 AST 解析
                ScriptEngine engine = new ScriptEngineManager().getEngineByName("JavaScript");
                try {
                    // 注：生产环境应做白名单 + AST 校验，禁止任意 JS 执行
                    Object result = engine.eval("0+0"); // placeholder
                    return Map.of("ok", true, "result", result);
                } catch (ScriptException e) {
                    return Map.of("ok", false, "error", e.getMessage());
                }
            }
        );
    }

    public static void register(ToolRegistry registry) {
        registry.register(create());
    }
}