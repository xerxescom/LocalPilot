"""ToolExecutor 白名单、校验、超时与异常恢复单元测试。"""

import asyncio
import json

from pydantic import Field

from localpilot.tools.executor import ToolExecutor, serialize_tool_result
from localpilot.tools.models import (
    ToolArguments,
    ToolCall,
    ToolDefinition,
    ToolErrorCode,
    ToolResult,
    ToolRisk,
)
from localpilot.tools.registry import ToolRegistry


class _EchoArgs(ToolArguments):
    text: str = Field(min_length=1)


class _SlowTool:
    """模拟慢速工具触发超时。"""

    definition = ToolDefinition(
        name="slow_tool",
        description="延迟超过限制的工具。",
        risk=ToolRisk.READ_ONLY,
        arguments_model=_EchoArgs,
    )

    async def execute(
        self,
        *,
        call_id: str,
        arguments: ToolArguments,
    ) -> ToolResult:
        await asyncio.sleep(0.2)
        return ToolResult.succeeded(call_id=call_id, tool_name="slow_tool")


class _CrashTool:
    """模拟内部抛出未捕获异常的工具。"""

    definition = ToolDefinition(
        name="crash_tool",
        description="会抛出异常的工具。",
        risk=ToolRisk.READ_ONLY,
        arguments_model=_EchoArgs,
    )

    async def execute(
        self,
        *,
        call_id: str,
        arguments: ToolArguments,
    ) -> ToolResult:
        raise RuntimeError("sensitive internal detail")


class _EchoTool:
    """正常返回输入参数的工具。"""

    definition = ToolDefinition(
        name="echo_tool",
        description="回显输入文本。",
        risk=ToolRisk.READ_ONLY,
        arguments_model=_EchoArgs,
    )

    async def execute(
        self,
        *,
        call_id: str,
        arguments: ToolArguments,
    ) -> ToolResult:
        assert isinstance(arguments, _EchoArgs)
        return ToolResult.succeeded(
            call_id=call_id,
            tool_name="echo_tool",
            data={"echo": arguments.text},
        )


def test_executor_handles_unknown_invalid_timeout_and_crash() -> None:
    """未知工具、坏参数、超时与内部崩溃都应转化为标准 ToolResult。"""
    registry = ToolRegistry([_SlowTool(), _CrashTool(), _EchoTool()])
    executor = ToolExecutor(registry, tool_timeout_seconds=0.05)

    unknown = asyncio.run(
        executor.execute(ToolCall(call_id="1", name="delete_file", arguments={}))
    )
    assert unknown.error is not None
    assert unknown.error.code is ToolErrorCode.UNKNOWN_TOOL

    malformed = asyncio.run(
        executor.execute(
            ToolCall(
                call_id="2",
                name="echo_tool",
                arguments={},
                arguments_error="工具参数不是合法的 JSON 字符串",
            )
        )
    )
    assert malformed.error is not None
    assert malformed.error.code is ToolErrorCode.INVALID_ARGUMENTS

    extra_field = asyncio.run(
        executor.execute(
            ToolCall(
                call_id="3",
                name="echo_tool",
                arguments={"text": "hi", "extra": 1},
            )
        )
    )
    assert extra_field.error is not None
    assert extra_field.error.code is ToolErrorCode.INVALID_ARGUMENTS

    timeout_res = asyncio.run(
        executor.execute(
            ToolCall(call_id="4", name="slow_tool", arguments={"text": "wait"})
        )
    )
    assert timeout_res.error is not None
    assert timeout_res.error.code is ToolErrorCode.TOOL_TIMEOUT

    crash_res = asyncio.run(
        executor.execute(
            ToolCall(call_id="5", name="crash_tool", arguments={"text": "boom"})
        )
    )
    assert crash_res.error is not None
    assert crash_res.error.code is ToolErrorCode.TOOL_EXECUTION_ERROR
    assert "sensitive internal detail" not in crash_res.error.message


def test_serialize_tool_result_truncates_safely_with_valid_json() -> None:
    """超出预算时截断结果仍应保持合法 JSON。"""
    huge = ToolResult.succeeded(
        call_id="6",
        tool_name="echo_tool",
        data={"echo": "x" * 2_000},
    )
    rendered = serialize_tool_result(huge, max_chars=400)
    assert len(rendered) <= 400
    parsed = json.loads(rendered)
    assert parsed["truncated"] is True
