"""授权根目录与统一安全路径解析器。"""

import os
import stat
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

from localpilot.tools.models import ToolErrorCode


class PathSecurityError(Exception):
    """路径不合法或越界时抛出的受控错误，绝不暴露宿主机绝对路径。"""

    def __init__(self, code: ToolErrorCode, message: str) -> None:
        self.code = code
        self.message = message
        super().__init__(message)


@dataclass(frozen=True, slots=True)
class ResolvedPath:
    """经过沙箱校验后的内部绝对路径与对模型可见的逻辑相对路径。"""

    absolute_path: Path
    logical_path: str


def _is_reparse_link(path: Path) -> bool:
    """判断路径对象是否为符号链接或 Windows junction。"""
    if path.is_symlink():
        return True
    is_junction = getattr(os.path, "isjunction", None)
    if callable(is_junction):
        return bool(is_junction(path))
    return False


def _has_hidden_attribute(path: Path) -> bool:
    """在支持的平台上检查操作系统隐藏文件属性。"""
    hidden_flag = getattr(stat, "FILE_ATTRIBUTE_HIDDEN", 0)
    if not hidden_flag:
        return False
    try:
        file_stat = path.lstat()
    except OSError:
        return False
    attrs = getattr(file_stat, "st_file_attributes", 0)
    return bool(attrs & hidden_flag)


class SafePathResolver:
    """将模型提供的逻辑相对路径限制在单个显式授权的根目录内。"""

    def __init__(self, root_path: Path) -> None:
        """校验授权根目录存在且为目录（不要求它跳过父级隐藏属性）。"""
        if not root_path.exists() or not root_path.is_dir():
            raise ValueError("授权根目录不存在或不是目录")
        if _is_reparse_link(root_path):
            raise ValueError("授权根目录不能是符号链接或 junction")
        self._root = root_path.resolve(strict=True)

    @property
    def root_path(self) -> Path:
        """返回已规范化的授权根目录，仅供服务端内部工具使用。"""
        return self._root

    def resolve_relative(
        self,
        raw_path: str,
        *,
        allow_root: bool = False,
    ) -> ResolvedPath:
        """解析逻辑相对路径，拒绝越界、隐藏段、盘符、UNC 与链接。"""
        if "\x00" in raw_path:
            raise PathSecurityError(
                ToolErrorCode.INVALID_PATH,
                "路径包含非法空字符",
            )

        stripped = raw_path.strip()
        if not stripped:
            raise PathSecurityError(
                ToolErrorCode.INVALID_PATH,
                "路径不能为空",
            )

        if stripped == ".":
            if allow_root:
                return ResolvedPath(absolute_path=self._root, logical_path=".")
            raise PathSecurityError(
                ToolErrorCode.INVALID_PATH,
                "不能把根目录 `.` 作为文件路径",
            )

        if "\\" in stripped:
            raise PathSecurityError(
                ToolErrorCode.INVALID_PATH,
                "路径必须使用 `/` 作为逻辑分隔符",
            )

        if stripped.startswith("//") or stripped.startswith("/"):
            raise PathSecurityError(
                ToolErrorCode.PATH_OUTSIDE_ROOT,
                "只允许使用授权根目录内的相对路径",
            )

        windows_drive = PureWindowsPath(stripped).drive
        if windows_drive or ":" in stripped.split("/", maxsplit=1)[0]:
            raise PathSecurityError(
                ToolErrorCode.PATH_OUTSIDE_ROOT,
                "不允许使用盘符或绝对路径",
            )

        segments = stripped.split("/")
        for segment in segments:
            if not segment or segment in {".", ".."}:
                raise PathSecurityError(
                    ToolErrorCode.PATH_OUTSIDE_ROOT,
                    "路径包含非法的空段或相对跳转段",
                )
            if segment.startswith("."):
                raise PathSecurityError(
                    ToolErrorCode.INVALID_PATH,
                    "不允许访问隐藏文件或隐藏目录",
                )

        # 从授权根目录逐段检查，只校验根目录内部对象，避免误伤 pytest tmp_path 等上级隐藏目录。
        current = self._root
        for segment in segments:
            current = current / segment
            if current.exists() or current.is_symlink():
                if _is_reparse_link(current):
                    raise PathSecurityError(
                        ToolErrorCode.LINK_NOT_ALLOWED,
                        "不允许访问符号链接或目录联接",
                    )
                if _has_hidden_attribute(current):
                    raise PathSecurityError(
                        ToolErrorCode.INVALID_PATH,
                        "不允许访问隐藏文件或隐藏目录",
                    )

        resolved = current.resolve()
        if not resolved.is_relative_to(self._root):
            raise PathSecurityError(
                ToolErrorCode.PATH_OUTSIDE_ROOT,
                "请求路径不在授权根目录内",
            )

        return ResolvedPath(
            absolute_path=resolved,
            logical_path="/".join(segments),
        )

    def is_safe_entry(self, path: Path) -> bool:
        """用于目录遍历时过滤隐藏对象与符号链接/junction。"""
        if path.name.startswith("."):
            return False
        if _is_reparse_link(path):
            return False
        if _has_hidden_attribute(path):
            return False
        try:
            return path.resolve().is_relative_to(self._root)
        except OSError:
            return False
