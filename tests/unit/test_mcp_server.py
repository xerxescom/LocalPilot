"""MCP Server 内存端到端测试（tools/list、tools/call、沙箱边界与执行护栏）。"""

import asyncio
import json
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import cast

import pytest
from mcp import types
from mcp.client.session import ClientSession
from mcp.shared.memory import create_connected_server_and_client_session
from pydantic import Field

from localpilot.core.config import FileToolSettings
from localpilot.mcp.__main__ import build_runtime, parse_args
from localpilot.mcp.server import create_mcp_server
from localpilot.tools.executor import ToolExecutor
from localpilot.tools.factory import build_tool_registry
from localpilot.tools.models import (
    ToolArguments,
    ToolDefinition,
    ToolResult,
    ToolRisk,
)
from localpilot.tools.registry import ToolRegistry


def _parse_call_result(result: types.CallToolResult) -> dict[str, object]:
    """校验 CallToolResult 包含单个 TextContent 并解析为 JSON 对象。"""
    assert len(result.content) == 1
    block = result.content[0]
    assert isinstance(block, types.TextContent)
    parsed = json.loads(block.text)
    assert isinstance(parsed, dict)
    return cast(dict[str, object], parsed)


async def _with_mcp_session(
    registry: ToolRegistry,
    executor: ToolExecutor,
    callback: Callable[[ClientSession], Awaitable[None]],
) -> None:
    """在纯内存连接中启动 MCP Server 与 ClientSession 并执行测试回调。"""
    server = create_mcp_server(registry, executor)
    async with create_connected_server_and_client_session(server) as session:
        await session.initialize()
        await callback(session)


def test_mcp_list_tools_default_deny_when_unconfigured() -> None:
    """未配置任何授权目录时，MCP Server 必须保持默认拒绝（0 个工具）。"""
    registry = build_tool_registry(FileToolSettings(root_path=None, kb_path=None))
    executor = ToolExecutor(registry)

    async def scenario(session: ClientSession) -> None:
        listed = await session.list_tools()
        assert listed.tools == []

    asyncio.run(_with_mcp_session(registry, executor, scenario))


def test_mcp_list_tools_and_normal_calls(tmp_path: Path) -> None:
    """配置工作区与知识库后，应暴露 3 个只读工具并正常返回结构化结果。"""
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / "guide.md").write_text(
        "# 架构指南\nLocalPilot 使用 SafePathResolver 限制文件访问。\n",
        encoding="utf-8",
    )
    (workspace / "notes.txt").write_text("line1\nline2\nline3\n", encoding="utf-8")

    registry = build_tool_registry(
        FileToolSettings(root_path=workspace, kb_path=workspace)
    )
    executor = ToolExecutor(registry)

    async def scenario(session: ClientSession) -> None:
        listed = await session.list_tools()
        tool_names = [tool.name for tool in listed.tools]
        assert tool_names == [
            "search_files",
            "read_text_file",
            "search_knowledge_base",
        ]

        for tool in listed.tools:
            assert tool.inputSchema.get("type") == "object"
            assert tool.inputSchema.get("additionalProperties") is False
            assert tool.annotations is not None
            assert tool.annotations.readOnlyHint is True
            assert tool.annotations.destructiveHint is False
            assert tool.annotations.openWorldHint is False

        search_res = await session.call_tool("search_files", {"query": "guide"})
        assert search_res.isError is False
        search_payload = _parse_call_result(search_res)
        assert search_payload["ok"] is True
        search_data = cast(dict[str, object], search_payload["data"])
        matches = cast(list[dict[str, object]], search_data["matches"])
        assert len(matches) == 1
        assert matches[0]["path"] == "guide.md"

        read_res = await session.call_tool(
            "read_text_file",
            {"path": "notes.txt", "start_line": 2, "max_lines": 1},
        )
        assert read_res.isError is False
        read_payload = _parse_call_result(read_res)
        assert read_payload["ok"] is True
        read_data = cast(dict[str, object], read_payload["data"])
        assert read_data["content"] == "line2"
        assert read_data["start_line"] == 2
        assert read_data["end_line"] == 2

        kb_res = await session.call_tool(
            "search_knowledge_base",
            {"query": "SafePathResolver", "top_k": 2},
        )
        assert kb_res.isError is False
        kb_payload = _parse_call_result(kb_res)
        assert kb_payload["ok"] is True
        kb_data = cast(dict[str, object], kb_payload["data"])
        hits = cast(list[dict[str, object]], kb_data["results"])
        assert len(hits) >= 1
        assert hits[0]["citation_id"] == "[1]"
        assert hits[0]["source"] == "guide.md"
        assert hits[0]["start_line"] == 1

    asyncio.run(_with_mcp_session(registry, executor, scenario))


def test_mcp_call_tool_enforces_sandbox_and_validation(tmp_path: Path) -> None:
    """越界、隐藏文件、未知工具与非法参数均应返回 isError=True 且不泄露宿主机路径。"""
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    (workspace / ".env").write_text("SECRET=1\n", encoding="utf-8")
    (tmp_path / "secret.txt").write_text("outside\n", encoding="utf-8")
    (workspace / "hello.txt").write_text("hello\n", encoding="utf-8")

    registry = build_tool_registry(FileToolSettings(root_path=workspace))
    executor = ToolExecutor(registry)
    host_prefix = str(tmp_path)

    async def scenario(session: ClientSession) -> None:
        outside_res = await session.call_tool(
            "read_text_file",
            {"path": "../secret.txt"},
        )
        assert outside_res.isError is True
        outside_payload = _parse_call_result(outside_res)
        assert outside_payload["ok"] is False
        outside_err = cast(dict[str, str], outside_payload["error"])
        assert outside_err["code"] == "path_outside_root"
        assert host_prefix not in json.dumps(outside_payload, ensure_ascii=False)

        hidden_res = await session.call_tool("read_text_file", {"path": ".env"})
        assert hidden_res.isError is True
        hidden_payload = _parse_call_result(hidden_res)
        hidden_err = cast(dict[str, str], hidden_payload["error"])
        assert hidden_err["code"] == "invalid_path"
        assert host_prefix not in json.dumps(hidden_payload, ensure_ascii=False)

        unknown_res = await session.call_tool("delete_file", {"path": "hello.txt"})
        assert unknown_res.isError is True
        unknown_payload = _parse_call_result(unknown_res)
        unknown_err = cast(dict[str, str], unknown_payload["error"])
        assert unknown_err["code"] == "unknown_tool"

        bad_name_res = await session.call_tool("BAD-NAME", {})
        assert bad_name_res.isError is True
        bad_name_payload = _parse_call_result(bad_name_res)
        bad_name_err = cast(dict[str, str], bad_name_payload["error"])
        assert bad_name_err["code"] == "unknown_tool"

        extra_arg_res = await session.call_tool(
            "read_text_file",
            {"path": "hello.txt", "extra": "forbidden"},
        )
        assert extra_arg_res.isError is True
        extra_arg_payload = _parse_call_result(extra_arg_res)
        extra_arg_err = cast(dict[str, str], extra_arg_payload["error"])
        assert extra_arg_err["code"] == "invalid_arguments"

        bad_type_res = await session.call_tool(
            "read_text_file",
            {"path": "hello.txt", "start_line": "1"},
        )
        assert bad_type_res.isError is True
        bad_type_payload = _parse_call_result(bad_type_res)
        bad_type_err = cast(dict[str, str], bad_type_payload["error"])
        assert bad_type_err["code"] == "invalid_arguments"

    asyncio.run(_with_mcp_session(registry, executor, scenario))


class _DummyArgs(ToolArguments):
    text: str = Field(min_length=1)


class _SlowTool:
    definition = ToolDefinition(
        name="slow_tool",
        description="用于验证超时护栏的慢速工具。",
        risk=ToolRisk.READ_ONLY,
        arguments_model=_DummyArgs,
    )

    async def execute(
        self,
        *,
        call_id: str,
        arguments: ToolArguments,
    ) -> ToolResult:
        await asyncio.sleep(0.2)
        return ToolResult.succeeded(call_id=call_id, tool_name="slow_tool")


class _LargeOutputTool:
    definition = ToolDefinition(
        name="large_tool",
        description="用于验证输出预算截断的工具。",
        risk=ToolRisk.READ_ONLY,
        arguments_model=_DummyArgs,
    )

    async def execute(
        self,
        *,
        call_id: str,
        arguments: ToolArguments,
    ) -> ToolResult:
        assert isinstance(arguments, _DummyArgs)
        return ToolResult.succeeded(
            call_id=call_id,
            tool_name="large_tool",
            data={"blob": arguments.text * 1_000},
        )


def test_mcp_preserves_executor_timeout_and_output_budget() -> None:
    """MCP Server 必须复用 ToolExecutor 的超时熔断与字符预算截断护栏。"""
    registry = ToolRegistry([_SlowTool(), _LargeOutputTool()])
    executor = ToolExecutor(
        registry,
        tool_timeout_seconds=0.05,
        max_output_chars=300,
    )

    async def scenario(session: ClientSession) -> None:
        timeout_res = await session.call_tool("slow_tool", {"text": "wait"})
        assert timeout_res.isError is True
        timeout_payload = _parse_call_result(timeout_res)
        timeout_err = cast(dict[str, str], timeout_payload["error"])
        assert timeout_err["code"] == "tool_timeout"

        large_res = await session.call_tool("large_tool", {"text": "abc"})
        assert large_res.isError is False
        assert isinstance(large_res.content[0], types.TextContent)
        assert len(large_res.content[0].text) <= 300
        large_payload = _parse_call_result(large_res)
        assert large_payload["truncated"] is True

    asyncio.run(_with_mcp_session(registry, executor, scenario))


def test_cli_parse_args_and_build_runtime(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """CLI 参数解析与 build_runtime 应支持显式覆盖授权目录。"""
    workspace = tmp_path / "ws"
    kb = tmp_path / "kb"
    workspace.mkdir()
    kb.mkdir()

    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("LOCALPILOT_FILE_ROOT_PATH", raising=False)
    monkeypatch.delenv("LOCALPILOT_FILE_KB_PATH", raising=False)

    empty_registry, _ = build_runtime()
    assert len(empty_registry) == 0

    args = parse_args(["--root-path", str(workspace), "--kb-path", str(kb)])
    assert args.root_path == workspace
    assert args.kb_path == kb

    configured_registry, executor = build_runtime(
        root_path=args.root_path,
        kb_path=args.kb_path,
    )
    assert [defn.name for defn in configured_registry.definitions] == [
        "search_files",
        "read_text_file",
        "search_knowledge_base",
    ]
    assert executor.max_output_chars > 0
