package net.acabridge.kb.tools.builtin;

import net.acabridge.kb.tools.FunctionTool;
import net.acabridge.kb.tools.Tool;
import net.acabridge.kb.tools.ToolRegistry;

import java.time.ZoneId;
import java.time.ZonedDateTime;
import java.time.format.DateTimeFormatter;
import java.util.Map;

/**
 * CurrentTimeTool · 当前时间（Java 端）。
 *
 * <p>Python 对照：{@code python/src/eol_kb/tools/builtin/current_time.py}
 */
public class CurrentTimeTool {

    public static Tool create() {
        return new FunctionTool(
            "current_time",
            "获取指定时区的当前时间",
            Map.of(
                "type", "object",
                "properties", Map.of(
                    "tz", Map.of("type", "string", "description", "时区名（默认 Asia/Shanghai）", "default", "Asia/Shanghai")
                ),
                "required", java.util.List.of()
            ),
            () -> {
                ZoneId zone = ZoneId.of("Asia/Shanghai");
                ZonedDateTime now = ZonedDateTime.now(zone);
                return Map.of(
                    "ok", true,
                    "tz", zone.getId(),
                    "iso", now.format(DateTimeFormatter.ISO_OFFSET_DATE_TIME),
                    "timestamp", now.toEpochSecond()
                );
            }
        );
    }

    public static void register(ToolRegistry registry) {
        registry.register(create());
    }
}