"""eol-knowledge-agent 统一配置（pydantic-settings）。

Java 对照：resources/application.yml（每个配置项一一对应）。
"""
from eol_kb.config.settings import Settings, get_settings

__all__ = ["Settings", "get_settings"]