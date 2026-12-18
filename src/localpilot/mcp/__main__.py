"""LocalPilot 标准 stdio MCP Server CLI 入口（python -m localpilot.mcp）。"""

import argparse
import asyncio
import logging
import sys
from collections.abc import Sequence
from pathlib import Path

from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

from localpilot.core.config import AgentSettings, FileToolSettings
from localpilot.mcp.server import create_mcp_server
from localpilot.tools.executor import ToolExecutor
from localpilot.tools.factory import build_tool_registry
from localpilot.tools.registry import ToolRegistry


def _configure_stderr_logging() -> None:
    """将日志全部定向到 stderr，防止污染 stdio JSON-RPC 通信流。"""
    logging.basicConfig(
        level=logging.INFO,
        stream=sys.stderr,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        force=True,
    )


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """解析可选的沙箱目录覆盖参数。"""
    parser = argparse.ArgumentParser(
        prog="localpilot-mcp",
        description="LocalPilot 受控只读工具与本地知识库 MCP Server（stdio）",
    )
    parser.add_argument(
        "--root-path",
        type=Path,
        default=None,
        help="覆盖 LOCALPILOT_FILE_ROOT_PATH 的授权工作区根目录",
    )
    parser.add_argument(
        "--kb-path",
        type=Path,
        default=None,
        help="覆盖 LOCALPILOT_FILE_KB_PATH 的本地知识库根目录",
    )
    return parser.parse_args(list(argv) if argv is not None else None)


def build_runtime(
    *,
    root_path: Path | None = None,
    kb_path: Path | None = None,
) -> tuple[ToolRegistry, ToolExecutor]:
    """根据环境变量与 CLI 覆盖项装配 ToolRegistry 与 ToolExecutor。"""
    base_file_settings = FileToolSettings()
    file_settings = FileToolSettings(
        root_path=root_path if root_path is not None else base_file_settings.root_path,
        kb_path=kb_path if kb_path is not None else base_file_settings.kb_path,
    )
    agent_settings = AgentSettings()

    registry = build_tool_registry(file_settings)
    executor = ToolExecutor(
        registry,
        tool_timeout_seconds=agent_settings.tool_timeout_seconds,
        max_output_chars=agent_settings.max_tool_output_chars,
    )
    return registry, executor


async def _run_stdio(server: Server[object]) -> None:
    """通过标准输入输出运行 MCP Server 会话。"""
    async with stdio_server() as (read_stream, write_stream):
        await server.run(
            read_stream,
            write_stream,
            server.create_initialization_options(),
        )


def main(argv: Sequence[str] | None = None) -> None:
    """CLI 入口：初始化日志、装配受控工具并启动 stdio MCP Server。"""
    _configure_stderr_logging()
    args = parse_args(argv)
    registry, executor = build_runtime(
        root_path=args.root_path,
        kb_path=args.kb_path,
    )
    server = create_mcp_server(registry, executor)
    asyncio.run(_run_stdio(server))


if __name__ == "__main__":
    main()
