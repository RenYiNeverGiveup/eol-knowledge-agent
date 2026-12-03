package net.acabridge.kb.tools;

import java.util.Map;

/**
 * Tool 接口 · Java 端。
 *
 * <p>Python 对照：{@code python/src/eol_kb/tools/base.py} 中的 Tool 抽象类。
 * <p>设计文档：{@code shared/STATE_MACHINE.md}
 */
public interface Tool {
    String name();
    String description();
    Map<String, Object> parameters();

    /**
     * 同步执行（Java 端无 async，使用 CompletableFuture 包装）。
     */
    Map<String, Object> run(Map<String, Object> args) throws Exception;
}