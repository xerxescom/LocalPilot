"""工具注册表的单元测试。"""

import pytest

from localpilot.tools.base import Tool
from localpilot.tools.models import (
    JsonObject,
    ToolArguments,
    ToolDefinition,
    ToolResult,
    ToolRisk,
)
from localpilot.tools.registry import ToolRegistry


class EmptyArguments(ToolArguments):
    """测试用的无参数模型。"""


class FakeTool:
    """只用于验证注册行为，不访问真实文件系统。"""

    def __init__(self, name: str) -> None:
        self._definition = ToolDefinition(
            name=name,
            description=f"{name} 测试工具。",
            risk=ToolRisk.READ_ONLY,
            arguments_model=EmptyArguments,
        )

    @property
    def definition(self) -> ToolDefinition:
        """返回不可变的工具元数据。"""

        return self._definition

    async def execute(
        self,
        call_id: str,
        arguments: ToolArguments,
    ) -> ToolResult:
        """返回固定结果，使测试对象完整实现 Tool Protocol。"""

        data: JsonObject = {"received": arguments.model_dump(mode="json")}
        return ToolResult.succeeded(
            call_id=call_id,
            tool_name=self.definition.name,
            data=data,
        )


def test_registry_registers_and_queries_tools_in_order() -> None:
    """注册表按注册顺序暴露定义，方便生成稳定的模型请求。"""

    search_tool: Tool = FakeTool("search_files")
    read_tool: Tool = FakeTool("read_file")
    registry = ToolRegistry([search_tool, read_tool])

    assert len(registry) == 2
    assert "search_files" in registry
    assert registry.get("search_files") is search_tool
    assert registry.get("unknown_tool") is None
    assert [item.name for item in registry.definitions] == [
        "search_files",
        "read_file",
    ]


def test_registry_rejects_duplicate_tool_names() -> None:
    """同名工具会导致调用路由不确定，因此必须在启动阶段失败。"""

    registry = ToolRegistry([FakeTool("search_files")])

    with pytest.raises(ValueError, match="工具名称已注册：search_files"):
        registry.register(FakeTool("search_files"))
