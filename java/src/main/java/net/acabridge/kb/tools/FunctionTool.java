package net.acabridge.kb.tools;

import java.util.Map;
import java.util.concurrent.Callable;

/**
 * FunctionTool · 把 Callable 函数包装成 Tool。
 *
 * <p>Python 对照：{@code python/src/eol_kb/tools/base.py:FunctionTool}。
 */
public class FunctionTool implements Tool {

    private final String name;
    private final String description;
    private final Map<String, Object> parameters;
    private final Callable<Map<String, Object>> func;

    public FunctionTool(String name, String description, Map<String, Object> parameters,
                        Callable<Map<String, Object>> func) {
        this.name = name;
        this.description = description;
        this.parameters = parameters;
        this.func = func;
    }

    @Override public String name() { return name; }
    @Override public String description() { return description; }
    @Override public Map<String, Object> parameters() { return parameters; }

    @Override
    public Map<String, Object> run(Map<String, Object> args) throws Exception {
        return func.call();
    }
}