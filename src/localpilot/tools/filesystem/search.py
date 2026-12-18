"""按文件名或逻辑相对路径检索授权目录文件。"""

import asyncio
from collections import deque
from typing import Literal

from pydantic import Field

from localpilot.tools.filesystem.paths import PathSecurityError, SafePathResolver
from localpilot.tools.models import (
    JsonObject,
    JsonValue,
    ToolArguments,
    ToolDefinition,
    ToolErrorCode,
    ToolResult,
    ToolRisk,
)

MAX_SCANNED_ENTRIES = 10_000
MAX_MATCHES = 50


class SearchFilesArguments(ToolArguments):
    """`search_files` 工具的严格输入参数。"""

    root_id: Literal["workspace"] = Field(
        default="workspace",
        description="授权根目录标识，当前仅支持 workspace。",
    )
    query: str = Field(
        min_length=1,
        max_length=128,
        description="要匹配的文件名或相对路径子串（不区分大小写）。",
    )
    directory: str = Field(
        default=".",
        max_length=512,
        description="起始搜索的逻辑相对目录，默认为根目录 `.`。",
    )


class SearchFilesTool:
    """受控的文件检索工具（只匹配名称与相对路径，不泄露绝对路径）。"""

    def __init__(self, resolver: SafePathResolver) -> None:
        self._resolver = resolver
        self._definition = ToolDefinition(
            name="search_files",
            description=(
                "在授权 workspace 目录内按文件名或相对路径递归检索文件，"
                "返回逻辑相对路径与文件大小，最多返回 50 条。"
            ),
            risk=ToolRisk.READ_ONLY,
            arguments_model=SearchFilesArguments,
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
        """校验参数并在独立线程中执行目录扫描。"""
        if not isinstance(arguments, SearchFilesArguments):
            return ToolResult.failed(
                call_id=call_id,
                tool_name=self.definition.name,
                code=ToolErrorCode.INVALID_ARGUMENTS,
                message="工具参数类型不匹配",
            )

        query = arguments.query.strip()
        if not query:
            return ToolResult.failed(
                call_id=call_id,
                tool_name=self.definition.name,
                code=ToolErrorCode.INVALID_ARGUMENTS,
                message="搜索关键词不能为空",
            )

        try:
            data = await asyncio.to_thread(
                self._search_sync,
                query=query,
                directory=arguments.directory,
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

    def _search_sync(self, *, query: str, directory: str) -> JsonObject:
        """同步遍历授权目录并稳定排序输出。"""
        resolved_dir = self._resolver.resolve_relative(directory, allow_root=True)
        if not resolved_dir.absolute_path.exists():
            raise PathSecurityError(
                ToolErrorCode.FILE_NOT_FOUND,
                "指定的搜索目录不存在",
            )
        if not resolved_dir.absolute_path.is_dir():
            raise PathSecurityError(
                ToolErrorCode.NOT_A_REGULAR_FILE,
                "指定的搜索路径不是目录",
            )

        query_lower = query.lower()
        root = self._resolver.root_path
        queue = deque([resolved_dir.absolute_path])
        matches: list[tuple[str, int]] = []
        scanned_entries = 0
        truncated = False

        while queue:
            current_dir = queue.popleft()
            try:
                children = sorted(
                    current_dir.iterdir(),
                    key=lambda item: item.name.lower(),
                )
            except OSError:
                continue

            for child in children:
                scanned_entries += 1
                if scanned_entries > MAX_SCANNED_ENTRIES:
                    truncated = True
                    break

                if not self._resolver.is_safe_entry(child):
                    continue

                if child.is_dir():
                    queue.append(child)
                    continue

                if child.is_file():
                    logical_path = child.relative_to(root).as_posix()
                    if (
                        query_lower in child.name.lower()
                        or query_lower in logical_path.lower()
                    ):
                        try:
                            size_bytes = child.stat().st_size
                        except OSError:
                            continue
                        matches.append((logical_path, size_bytes))
                        if len(matches) >= MAX_MATCHES:
                            truncated = True
                            break

            if truncated:
                break

        matches.sort(key=lambda item: item[0])
        serialized_matches: list[JsonValue] = [
            {"path": path, "size_bytes": size} for path, size in matches
        ]
        return {
            "query": query,
            "directory": resolved_dir.logical_path,
            "matches": serialized_matches,
            "truncated": truncated,
            "scanned_entries": min(scanned_entries, MAX_SCANNED_ENTRIES),
        }
