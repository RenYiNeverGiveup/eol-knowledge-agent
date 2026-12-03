"""内置工具集：11 个工具覆盖 RAG / 计算 / 系统 / 业务 / 数据 五大场景。

★ 工具清单：
1. kb_search      RAG 检索
2. calculator     数学计算
3. get_user_info  用户信息（受 RBAC 权限约束）
4. current_time   当前时间
5. file_reader    文件读取
6. http_fetch     HTTP 请求
7. send_email     发送邮件（mock）
8. create_task    创建任务（mock）
9. datetime_diff  时间差计算
10. weather       天气查询（mock）
11. sql_query     SQL 查询（mock）

★ 注册方式：build_default_registry() 一键装配。

Java 对照：net.acabridge.kb.tools.builtin.*（同构 11 个工具）。
"""
from eol_kb.tools.builtin.calculator import register as register_calculator
from eol_kb.tools.builtin.create_task import register as register_create_task
from eol_kb.tools.builtin.current_time import register as register_current_time
from eol_kb.tools.builtin.datetime_tool import register as register_datetime_diff
from eol_kb.tools.builtin.file_reader import register as register_file_reader
from eol_kb.tools.builtin.get_user_info import register as register_get_user_info
from eol_kb.tools.builtin.http_fetch import register as register_http_fetch
from eol_kb.tools.builtin.kb_search import register as register_kb_search
from eol_kb.tools.builtin.send_email import register as register_send_email
from eol_kb.tools.builtin.sql_query import register as register_sql_query
from eol_kb.tools.builtin.weather import register as register_weather
from eol_kb.tools.registry import ToolRegistry


def build_default_registry(
    retriever=None,
    op_center_client=None,
    audit_service=None,
) -> ToolRegistry:
    """注册全部 11 个内置工具。

    Args:
        retriever: 知识库 HybridRetriever 实例（kb_search 需要）
        op_center_client: OperatingCenterClient 实例（get_user_info 需要）
        audit_service: AuditService 实例（可选，工具调用审计）
    """
    registry = ToolRegistry()
    register_kb_search(registry, retriever=retriever)
    register_calculator(registry)
    register_get_user_info(registry, op_center_client=op_center_client)
    register_current_time(registry)
    register_file_reader(registry)
    register_http_fetch(registry)
    register_send_email(registry, audit_service=audit_service)
    register_create_task(registry, audit_service=audit_service)
    register_datetime_diff(registry)
    register_weather(registry)
    register_sql_query(registry, audit_service=audit_service)
    return registry


__all__ = ["build_default_registry"]