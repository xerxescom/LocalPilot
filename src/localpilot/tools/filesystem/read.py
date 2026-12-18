"""按行号分段读取 UTF-8 文本文件。"""

import asyncio
from typing import Literal

from pydantic import Field

from localpilot.tools.filesystem.paths import PathSecurityError, SafePathResolver
from localpilot.tools.models import (
    JsonObject,
    ToolArguments,
    ToolDefinition,
    ToolErrorCode,
    ToolResult,
    ToolRisk,
)

MAX_FILE_SIZE_BYTES = 1_048_576
MAX_LINES_PER_READ = 500
MAX_OUTPUT_CHARS = 20_000


class ReadTextFileArguments(ToolArguments):
    """`read_text_file` 工具的严格输入参数。"""

    root_id: Literal["workspace"] = Field(
        default="workspace",
        description="授权根目录标识，当前仅支持 workspace。",
    )
    path: str = Field(
        min_length=1,
        max_length=512,
        description="授权根目录内的逻辑相对文件路径。",
    )
    start_line: int = Field(
        default=1,
        ge=1,
        description="起始读取行号（从 1 开始）。",
    )
    max_lines: int = Field(
        default=200,
        ge=1,
        le=MAX_LINES_PER_READ,
        description="本次最多读取的行数（上限 500）。",
    )


class ReadTextFileTool:
    """受控的 UTF-8 文本文件分段读取工具。"""

    def __init__(self, resolver: SafePathResolver) -> None:
        self._resolver = resolver
        self._definition = ToolDefinition(
            name="read_text_file",
            description=(
                "按行号分段读取授权 workspace 内的 UTF-8 文本文件，"
                "返回起止行号、总行数、正文内容与是否截断。"
            ),
            risk=ToolRisk.READ_ONLY,
            arguments_model=ReadTextFileArguments,
        )

    @property
    def definition(self) -> ToolDefinition:
        """返回工具元数据与 JSON Schema。"""
        return self._definition

    async def execute(
        self,
        *,
        call_id: str,
        arguments: ToolArguments,
    ) -> ToolResult:
        """校验参数并在独立线程中读取目标文件。"""
        if not isinstance(arguments, ReadTextFileArguments):
            return ToolResult.failed(
                call_id=call_id,
                tool_name=self.definition.name,
                code=ToolErrorCode.INVALID_ARGUMENTS,
                message="工具参数类型不匹配",
            )

        try:
            data = await asyncio.to_thread(
                self._read_sync,
                raw_path=arguments.path,
                start_line=arguments.start_line,
                max_lines=arguments.max_lines,
            )
        except PathSecurityError as exc:
            return ToolResult.failed(
                call_id=call_id,
                tool_name=self.definition.name,
                code=exc.code,
                message=exc.message,
            )

        return ToolResult.succeeded(
            call_id=call_id,
            tool_name=self.definition.name,
            data=data,
        )

    def _read_sync(
        self,
        *,
        raw_path: str,
        start_line: int,
        max_lines: int,
    ) -> JsonObject:
        """同步检查文件边界并按行切片返回 UTF-8 内容。"""
        resolved = self._resolver.resolve_relative(raw_path, allow_root=False)
        target = resolved.absolute_path

        if not target.exists():
            raise PathSecurityError(
                ToolErrorCode.FILE_NOT_FOUND,
                "目标文件不存在",
            )
        if not target.is_file():
            raise PathSecurityError(
                ToolErrorCode.NOT_A_REGULAR_FILE,
                "目标路径不是普通文件",
            )

        size_bytes = target.stat().st_size
        if size_bytes > MAX_FILE_SIZE_BYTES:
            raise PathSecurityError(
                ToolErrorCode.FILE_TOO_LARGE,
                "文件大小超过 1 MiB 读取上限",
            )

        raw_bytes = target.read_bytes()
        if b"\x00" in raw_bytes:
            raise PathSecurityError(
                ToolErrorCode.UNSUPPORTED_ENCODING,
                "不支持读取二进制文件",
            )

        try:
            text = raw_bytes.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise PathSecurityError(
                ToolErrorCode.UNSUPPORTED_ENCODING,
                "文件不是有效的 UTF-8 文本",
            ) from exc

        lines = text.splitlines()
        total_lines = len(lines)
        if total_lines == 0 or start_line > total_lines:
            return {
                "path": resolved.logical_path,
                "start_line": start_line,
                "end_line": start_line - 1,
                "total_lines": total_lines,
                "content": "",
                "truncated": False,
            }

        selected = lines[start_line - 1 : start_line - 1 + max_lines]
        rendered_lines: list[str] = []
        used_chars = 0
        char_truncated = False

        for line in selected:
            addition = len(line) + (1 if rendered_lines else 0)
            if used_chars + addition > MAX_OUTPUT_CHARS:
                if not rendered_lines:
                    rendered_lines.append(line[:MAX_OUTPUT_CHARS])
                char_truncated = True
                break
            rendered_lines.append(line)
            used_chars += addition

        end_line = start_line + len(rendered_lines) - 1
        truncated = char_truncated or (end_line < total_lines)
        return {
            "path": resolved.logical_path,
            "start_line": start_line,
            "end_line": end_line,
            "total_lines": total_lines,
            "content": "\n".join(rendered_lines),
            "truncated": truncated,
        }
