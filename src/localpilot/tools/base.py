"""工具实现必须满足的最小协议。"""

from typing import Protocol

from localpilot.tools.models import ToolArguments, ToolDefinition, ToolResult


class Tool(Protocol):
    """一个可注册、可校验并可异步执行的受控工具。"""

    @property
    def definition(self) -> ToolDefinition:
        """返回工具名称、风险等级和参数 Schema。"""
        ...

    async def execute(
        self,
        *,
        call_id: str,
        arguments: ToolArguments,
    ) -> ToolResult:
        """执行已经通过当前工具参数模型校验的调用。"""
        ...
