"""把受控 ToolRegistry 与 ToolExecutor 映射为标准 MCP Server。"""

from typing import Any, cast
from uuid import uuid4

from mcp import types
from mcp.server.lowlevel import Server

from localpilot.tools.executor import ToolExecutor, serialize_tool_result
from localpilot.tools.models import (
    JsonObject,
    JsonValue,
    ToolCall,
    ToolDefinition,
    ToolErrorCode,
    ToolResult,
    ToolRisk,
)
from localpilot.tools.registry import ToolRegistry


def _to_mcp_tool(definition: ToolDefinition) -> types.Tool:
    """将 LocalPilot ToolDefinition 转换为标准 MCP Tool 描述。"""
    is_read_only = definition.risk is ToolRisk.READ_ONLY
    return types.Tool(
        name=definition.name,
        description=definition.description,
        inputSchema=cast(dict[str, Any], definition.parameters_schema()),
        annotations=types.ToolAnnotations(
            readOnlyHint=is_read_only,
            destructiveHint=False if is_read_only else None,
            openWorldHint=False,
        ),
    )


def create_mcp_server(
    registry: ToolRegistry,
    executor: ToolExecutor,
    *,
    server_name: str = "localpilot",
) -> Server[object]:
    """创建暴露受控工具白名单的 MCP low-level Server 实例。"""
    server: Server[object] = Server(server_name)

    async def handle_list_tools() -> list[types.Tool]:
        """按白名单稳定顺序返回所有已启用的工具定义。"""
        return [_to_mcp_tool(definition) for definition in registry.definitions]

    async def handle_call_tool(
        name: str,
        arguments: dict[str, object] | None,
    ) -> types.CallToolResult:
        """委托 ToolExecutor 执行工具校验、沙箱检查与预算截断。"""
        call_id = f"mcp-{uuid4().hex[:12]}"
        raw_args: JsonObject = cast(dict[str, JsonValue], dict(arguments or {}))

        try:
            call = ToolCall(
                call_id=call_id,
                name=name,
                arguments=raw_args,
            )
        except ValueError:
            result = ToolResult.failed(
                call_id=call_id,
                tool_name="unknown",
                code=ToolErrorCode.UNKNOWN_TOOL,
                message=f"未注册的工具：{name[:64]}",
            )
        else:
            result = await executor.execute(call)

        rendered = serialize_tool_result(
            result,
            max_chars=executor.max_output_chars,
        )
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=rendered)],
            isError=not result.ok,
        )

    # mcp SDK 的 list_tools 装饰器缺少类型标注；显式注册可保留内部实现并受 strict 检查。
    server.list_tools()(handle_list_tools)  # type: ignore[no-untyped-call]
    server.call_tool(validate_input=False)(handle_call_tool)

    return server
