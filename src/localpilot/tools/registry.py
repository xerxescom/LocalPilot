"""工具白名单注册表。"""

from collections.abc import Iterable

from localpilot.tools.base import Tool
from localpilot.tools.models import ToolDefinition


class ToolRegistry:
    """保存显式注册的工具，不负责参数校验或实际执行。"""

    def __init__(self, tools: Iterable[Tool] = ()) -> None:
        """按传入顺序注册工具，并立即拒绝重复名称。"""
        self._tools: dict[str, Tool] = {}
        for tool in tools:
            self.register(tool)

    def register(self, tool: Tool) -> None:
        """把工具加入白名单，名称冲突时拒绝静默覆盖。"""
        name = tool.definition.name
        if name in self._tools:
            raise ValueError(f"工具名称已注册：{name}")
        self._tools[name] = tool

    def get(self, name: str) -> Tool | None:
        """按协议名称查询工具；未知名称返回 None。"""
        return self._tools.get(name)

    @property
    def definitions(self) -> tuple[ToolDefinition, ...]:
        """按稳定注册顺序返回可提供给模型的工具定义。"""
        return tuple(tool.definition for tool in self._tools.values())

    def __contains__(self, name: object) -> bool:
        """支持使用 `name in registry` 检查白名单。"""
        return name in self._tools

    def __len__(self) -> int:
        """返回当前已注册工具数量。"""
        return len(self._tools)
