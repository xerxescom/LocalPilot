"""工具系统共享的领域模型。"""

import re
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType

from pydantic import BaseModel, ConfigDict

type JsonScalar = str | int | float | bool | None
type JsonValue = JsonScalar | list[JsonValue] | dict[str, JsonValue]
type JsonObject = Mapping[str, JsonValue]

_TOOL_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


def _normalize_non_blank(value: str, *, field_name: str) -> str:
    """清理必填字符串，并给领域校验提供统一错误信息。"""
    normalized = value.strip()
    if not normalized:
        raise ValueError(f"{field_name}不能为空")
    return normalized


def _normalize_tool_name(value: str) -> str:
    """校验工具名采用稳定的 lower_snake_case 协议格式。"""
    normalized = _normalize_non_blank(value, field_name="工具名称")
    if _TOOL_NAME_PATTERN.fullmatch(normalized) is None:
        raise ValueError("工具名称必须是最长 64 位的 lower_snake_case")
    return normalized


class ToolArguments(BaseModel):
    """所有工具参数模型的严格基类。

    strict 模式禁止 Pydantic 自动把错误类型转换成目标类型；extra=forbid
    防止模型发送 Schema 之外的参数。
    """

    model_config = ConfigDict(strict=True, extra="forbid")


class ToolRisk(StrEnum):
    """工具执行可能产生的最高风险级别。"""

    READ_ONLY = "read_only"
    SIDE_EFFECT = "side_effect"


class ToolErrorCode(StrEnum):
    """工具层稳定错误码，供 API、模型和审计日志共同使用。"""

    UNKNOWN_TOOL = "unknown_tool"
    INVALID_ARGUMENTS = "invalid_arguments"
    ROOT_NOT_CONFIGURED = "root_not_configured"
    ROOT_READ_ONLY = "root_read_only"
    INVALID_PATH = "invalid_path"
    PATH_OUTSIDE_ROOT = "path_outside_root"
    LINK_NOT_ALLOWED = "link_not_allowed"
    FILE_NOT_FOUND = "file_not_found"
    NOT_A_REGULAR_FILE = "not_a_regular_file"
    FILE_TOO_LARGE = "file_too_large"
    UNSUPPORTED_ENCODING = "unsupported_encoding"
    DESTINATION_EXISTS = "destination_exists"
    CONFIRMATION_REQUIRED = "confirmation_required"
    CONFIRMATION_EXPIRED = "confirmation_expired"
    CONFIRMATION_ALREADY_USED = "confirmation_already_used"
    FILE_CHANGED_SINCE_CONFIRMATION = "file_changed_since_confirmation"
    TOOL_ROUND_LIMIT = "tool_round_limit"
    RESOURCE_LIMIT_EXCEEDED = "resource_limit_exceeded"
    TOOL_TIMEOUT = "tool_timeout"
    TOOL_EXECUTION_ERROR = "tool_execution_error"
    KB_NOT_CONFIGURED = "kb_not_configured"


@dataclass(frozen=True, slots=True)
class ToolDefinition:
    """提供给模型和执行器的工具元数据。"""

    name: str
    description: str
    risk: ToolRisk
    arguments_model: type[ToolArguments]

    def __post_init__(self) -> None:
        """校验名称、说明和参数 Schema 的安全约束。"""
        name = _normalize_tool_name(self.name)
        description = _normalize_non_blank(self.description, field_name="工具说明")
        if len(description) > 1024:
            raise ValueError("工具说明不能超过 1024 个字符")

        if not issubclass(self.arguments_model, ToolArguments):
            raise TypeError("工具参数模型必须继承 ToolArguments")

        parameters = self.arguments_model.model_json_schema()
        if parameters.get("type") != "object":
            raise ValueError("工具参数 Schema 的顶层类型必须是 object")
        if parameters.get("additionalProperties") is not False:
            raise ValueError("工具参数 Schema 必须禁止额外字段")

        object.__setattr__(self, "name", name)
        object.__setattr__(self, "description", description)

    def parameters_schema(self) -> dict[str, object]:
        """按需生成传给模型的 JSON Schema，避免维护重复定义。"""
        return self.arguments_model.model_json_schema()


@dataclass(frozen=True, slots=True)
class ToolCall:
    """模型提出的一次工具调用；若参数 JSON 解析失败则附带错误信息。"""

    call_id: str
    name: str
    arguments: JsonObject
    arguments_error: str | None = None

    def __post_init__(self) -> None:
        """校验调用标识与名称，并复制顶层参数防止外部修改。"""
        call_id = _normalize_non_blank(self.call_id, field_name="工具调用 ID")
        if len(call_id) > 256:
            raise ValueError("工具调用 ID 不能超过 256 个字符")

        object.__setattr__(self, "call_id", call_id)
        object.__setattr__(self, "name", _normalize_tool_name(self.name))
        object.__setattr__(
            self,
            "arguments",
            MappingProxyType(dict(self.arguments)),
        )
        if self.arguments_error is not None:
            object.__setattr__(
                self,
                "arguments_error",
                _normalize_non_blank(
                    self.arguments_error,
                    field_name="参数解析错误说明",
                ),
            )


@dataclass(frozen=True, slots=True)
class ToolError:
    """一次可安全返回给模型和 API 的工具错误。"""

    code: ToolErrorCode
    message: str

    def __post_init__(self) -> None:
        """错误必须包含面向调用方的非空说明。"""
        object.__setattr__(
            self,
            "message",
            _normalize_non_blank(self.message, field_name="工具错误说明"),
        )


@dataclass(frozen=True, slots=True)
class ToolResult:
    """工具成功数据或标准错误，两者必须且只能存在一个。"""

    call_id: str
    tool_name: str
    data: JsonObject | None = None
    error: ToolError | None = None

    def __post_init__(self) -> None:
        """保持结果状态互斥，并复制成功数据的顶层映射。"""
        if (self.data is None) == (self.error is None):
            raise ValueError("工具结果必须且只能包含 data 或 error")

        object.__setattr__(
            self,
            "call_id",
            _normalize_non_blank(self.call_id, field_name="工具调用 ID"),
        )
        object.__setattr__(
            self,
            "tool_name",
            _normalize_tool_name(self.tool_name),
        )
        if self.data is not None:
            object.__setattr__(self, "data", MappingProxyType(dict(self.data)))

    @property
    def ok(self) -> bool:
        """返回工具是否执行成功。"""
        return self.error is None

    @classmethod
    def succeeded(
        cls,
        *,
        call_id: str,
        tool_name: str,
        data: JsonObject | None = None,
    ) -> "ToolResult":
        """构造成功结果；没有业务数据时使用空对象。"""
        return cls(
            call_id=call_id,
            tool_name=tool_name,
            data=data if data is not None else {},
        )

    @classmethod
    def failed(
        cls,
        *,
        call_id: str,
        tool_name: str,
        code: ToolErrorCode,
        message: str,
    ) -> "ToolResult":
        """构造不携带成功数据的标准失败结果。"""
        return cls(
            call_id=call_id,
            tool_name=tool_name,
            error=ToolError(code=code, message=message),
        )
