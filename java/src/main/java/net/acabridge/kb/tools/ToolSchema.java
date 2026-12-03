package net.acabridge.kb.tools;

import lombok.AllArgsConstructor;
import lombok.Data;

/**
 * ToolSchema · 工具元数据（喂给 LLM 的 schema）。
 */
@Data
@AllArgsConstructor
public class ToolSchema {
    private String name;
    private String description;
    private java.util.Map<String, Object> parameters;
}