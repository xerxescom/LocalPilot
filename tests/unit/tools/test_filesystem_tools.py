"""受控文件搜索与分段读取工具单元测试。"""

import asyncio
from pathlib import Path

from localpilot.tools.filesystem.paths import SafePathResolver
from localpilot.tools.filesystem.read import (
    MAX_FILE_SIZE_BYTES,
    ReadTextFileArguments,
    ReadTextFileTool,
)
from localpilot.tools.filesystem.search import (
    SearchFilesArguments,
    SearchFilesTool,
)
from localpilot.tools.models import ToolErrorCode


def test_search_files_sorts_results_and_ignores_hidden(tmp_path: Path) -> None:
    """搜索结果应按逻辑相对路径稳定排序，并跳过隐藏目录与隐藏文件。"""
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "b_guide.md").write_text("b", encoding="utf-8")
    (tmp_path / "docs" / "a_guide.md").write_text("aa", encoding="utf-8")
    (tmp_path / ".hidden").mkdir()
    (tmp_path / ".hidden" / "secret_guide.md").write_text("secret", encoding="utf-8")
    (tmp_path / ".env_guide").write_text("KEY=1", encoding="utf-8")

    tool = SearchFilesTool(SafePathResolver(tmp_path))
    result = asyncio.run(
        tool.execute(
            call_id="c1",
            arguments=SearchFilesArguments(query="guide"),
        )
    )

    assert result.ok is True
    assert result.data is not None
    assert result.data["matches"] == [
        {"path": "docs/a_guide.md", "size_bytes": 2},
        {"path": "docs/b_guide.md", "size_bytes": 1},
    ]
    assert result.data["truncated"] is False


def test_search_files_blocks_outside_directory(tmp_path: Path) -> None:
    """搜索目录越界时返回结构化 PATH_OUTSIDE_ROOT 错误。"""
    tool = SearchFilesTool(SafePathResolver(tmp_path))
    result = asyncio.run(
        tool.execute(
            call_id="c2",
            arguments=SearchFilesArguments(query="a", directory="../"),
        )
    )

    assert result.ok is False
    assert result.error is not None
    assert result.error.code is ToolErrorCode.PATH_OUTSIDE_ROOT


def test_read_text_file_reads_line_slices_and_utf8_bom(tmp_path: Path) -> None:
    """支持 UTF-8 BOM 与按行号分页读取。"""
    target = tmp_path / "notes.txt"
    content = "\ufeffline1\nline2\nline3\nline4\n"
    target.write_text(content, encoding="utf-8")

    tool = ReadTextFileTool(SafePathResolver(tmp_path))
    result = asyncio.run(
        tool.execute(
            call_id="c3",
            arguments=ReadTextFileArguments(
                path="notes.txt",
                start_line=2,
                max_lines=2,
            ),
        )
    )

    assert result.ok is True
    assert result.data == {
        "path": "notes.txt",
        "start_line": 2,
        "end_line": 3,
        "total_lines": 4,
        "content": "line2\nline3",
        "truncated": True,
    }


def test_read_text_file_rejects_missing_binary_and_oversized(
    tmp_path: Path,
) -> None:
    """缺失文件、二进制文件与超限文件均返回确定错误码。"""
    binary = tmp_path / "image.bin"
    binary.write_bytes(b"\x89PNG\r\n\x1a\n\x00\x01")

    large = tmp_path / "large.txt"
    large.write_bytes(b"a" * (MAX_FILE_SIZE_BYTES + 1))

    tool = ReadTextFileTool(SafePathResolver(tmp_path))

    missing_res = asyncio.run(
        tool.execute(
            call_id="c4",
            arguments=ReadTextFileArguments(path="missing.txt"),
        )
    )
    assert missing_res.ok is False
    assert missing_res.error is not None
    assert missing_res.error.code is ToolErrorCode.FILE_NOT_FOUND

    bin_res = asyncio.run(
        tool.execute(
            call_id="c5",
            arguments=ReadTextFileArguments(path="image.bin"),
        )
    )
    assert bin_res.ok is False
    assert bin_res.error is not None
    assert bin_res.error.code is ToolErrorCode.UNSUPPORTED_ENCODING

    large_res = asyncio.run(
        tool.execute(
            call_id="c6",
            arguments=ReadTextFileArguments(path="large.txt"),
        )
    )
    assert large_res.ok is False
    assert large_res.error is not None
    assert large_res.error.code is ToolErrorCode.FILE_TOO_LARGE
