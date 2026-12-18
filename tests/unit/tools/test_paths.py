"""SafePathResolver 沙箱路径解析安全测试。"""

from pathlib import Path

import pytest

from localpilot.tools.filesystem.paths import PathSecurityError, SafePathResolver
from localpilot.tools.models import ToolErrorCode


def test_safe_path_resolver_accepts_valid_relative_paths(tmp_path: Path) -> None:
    """合法的逻辑相对路径应正确解析为根目录内路径。"""
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    target = docs_dir / "guide.md"
    target.write_text("hello", encoding="utf-8")

    resolver = SafePathResolver(tmp_path)

    root_resolved = resolver.resolve_relative(".", allow_root=True)
    assert root_resolved.logical_path == "."
    assert root_resolved.absolute_path == tmp_path.resolve()

    file_resolved = resolver.resolve_relative("docs/guide.md")
    assert file_resolved.logical_path == "docs/guide.md"
    assert file_resolved.absolute_path == target.resolve()


@pytest.mark.parametrize(
    ("raw_path", "expected_code"),
    [
        ("", ToolErrorCode.INVALID_PATH),
        ("   ", ToolErrorCode.INVALID_PATH),
        ("docs\x00/guide.md", ToolErrorCode.INVALID_PATH),
        ("docs\\guide.md", ToolErrorCode.INVALID_PATH),
        ("/etc/passwd", ToolErrorCode.PATH_OUTSIDE_ROOT),
        ("//server/share/file.txt", ToolErrorCode.PATH_OUTSIDE_ROOT),
        ("C:/Windows/win.ini", ToolErrorCode.PATH_OUTSIDE_ROOT),
        ("C:secret.txt", ToolErrorCode.PATH_OUTSIDE_ROOT),
        ("../outside.txt", ToolErrorCode.PATH_OUTSIDE_ROOT),
        ("docs/../../outside.txt", ToolErrorCode.PATH_OUTSIDE_ROOT),
        ("docs/./guide.md", ToolErrorCode.PATH_OUTSIDE_ROOT),
        ("docs//guide.md", ToolErrorCode.PATH_OUTSIDE_ROOT),
        (".env", ToolErrorCode.INVALID_PATH),
        (".git/config", ToolErrorCode.INVALID_PATH),
    ],
)
def test_safe_path_resolver_blocks_traversal_and_unsafe_paths(
    tmp_path: Path,
    raw_path: str,
    expected_code: ToolErrorCode,
) -> None:
    """越界、盘符、UNC、反斜杠、空字符和隐藏路径必须全部拦截，且不泄露绝对路径。"""
    resolver = SafePathResolver(tmp_path)

    with pytest.raises(PathSecurityError) as exc_info:
        resolver.resolve_relative(raw_path)

    assert exc_info.value.code is expected_code
    assert str(tmp_path) not in exc_info.value.message


def test_safe_path_resolver_blocks_symlinks(tmp_path: Path) -> None:
    """指向根目录外部或内部的符号链接均不得被跟随。"""
    outside = tmp_path / "outside"
    outside.mkdir()
    secret = outside / "secret.txt"
    secret.write_text("top-secret", encoding="utf-8")

    workspace = tmp_path / "workspace"
    workspace.mkdir()
    link = workspace / "leak.txt"
    try:
        link.symlink_to(secret)
    except OSError:
        pytest.skip("当前系统权限不允许创建符号链接")

    resolver = SafePathResolver(workspace)
    with pytest.raises(PathSecurityError) as exc_info:
        resolver.resolve_relative("leak.txt")

    assert exc_info.value.code is ToolErrorCode.LINK_NOT_ALLOWED
    assert resolver.is_safe_entry(link) is False
