package net.acabridge.kb.tools;

import lombok.extern.slf4j.Slf4j;

import java.util.*;
import java.util.concurrent.*;

/**
 * ToolRegistry · Java 端工具注册中心。
 *
 * <p>Python 对照：{@code python/src/eol_kb/tools/registry.py:ToolRegistry}。
 */
@Slf4j
public class ToolRegistry {

    private final Map<String, Tool> tools = new ConcurrentHashMap<>();
    private final int defaultTimeoutSeconds;
    private final ExecutorService executor;

    public ToolRegistry() {
        this(30, Executors.newFixedThreadPool(8));
    }

    public ToolRegistry(int defaultTimeoutSeconds, ExecutorService executor) {
        this.defaultTimeoutSeconds = defaultTimeoutSeconds;
        this.executor = executor;
    }

    public void register(Tool tool) {
        tools.put(tool.name(), tool);
        log.info("[ToolRegistry] 注册 tool: {}", tool.name());
    }

    public boolean has(String name) { return tools.containsKey(name); }

    public Tool get(String name) {
        Tool t = tools.get(name);
        if (t == null) throw new IllegalArgumentException("Tool 未注册: " + name);
        return t;
    }

    public List<String> names() { return new ArrayList<>(tools.keySet()); }

    public List<ToolSchema> listSchemas() {
        List<ToolSchema> schemas = new ArrayList<>();
        for (Tool t : tools.values()) {
            schemas.add(new ToolSchema(t.name(), t.description(), t.parameters()));
        }
        return schemas;
    }

    /**
     * 同步执行（供节点调用，节点本身已是异步上下文）。
     */
    public Map<String, Object> executeSync(String name, Map<String, Object> args) {
        args = args == null ? Map.of() : args;
        try {
            Tool tool = get(name);
            Future<Map<String, Object>> future = executor.submit(() -> {
                try {
                    return tool.run(args);
                } catch (Exception e) {
                    return Map.of("ok", false, "name", name, "error", e.getMessage());
                }
            });
            Map<String, Object> result = future.get(defaultTimeoutSeconds, TimeUnit.SECONDS);
            Map<String, Object> wrapped = new HashMap<>(result);
            wrapped.putIfAbsent("ok", true);
            wrapped.put("name", name);
            return wrapped;
        } catch (TimeoutException e) {
            return Map.of("ok", false, "name", name, "error", "timeout");
        } catch (Exception e) {
            log.error("[ToolRegistry] 执行失败: {}", name, e);
            return Map.of("ok", false, "name", name, "error", e.getMessage());
        }
    }

    public void shutdown() {
        executor.shutdown();
    }
}