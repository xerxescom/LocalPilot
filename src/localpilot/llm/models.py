"""与具体模型服务无关的聊天领域模型。"""

from dataclasses import dataclass
from enum import StrEnum


class ChatRole(StrEnum):
    """聊天消息角色。"""

    SYSTEM = "system"
    USER = "user"
    ASSISTANT = "assistant"


@dataclass(frozen=True, slots=True)
class ChatMessage:
    """一次聊天中的单条不可变消息。"""

    role: ChatRole
    content: str

    def __post_init__(self) -> None:
        """校验消息必须包含有效文本。"""
        if not self.content.strip():
            raise ValueError("消息内容不能为空")


@dataclass(frozen=True, slots=True)
class ChatOptions:
    """一次模型调用可覆盖的通用生成参数。"""

    model: str | None = None
    temperature: float | None = None
    max_tokens: int | None = None

    def __post_init__(self) -> None:
        """校验通用生成参数，具体模型限制由适配器处理。"""
        if self.model is not None and not self.model.strip():
            raise ValueError("模型名称不能为空")
        if self.temperature is not None and not 0 <= self.temperature <= 2:
            raise ValueError("temperature 必须在 0 到 2 之间")
        if self.max_tokens is not None and self.max_tokens <= 0:
            raise ValueError("max_tokens 必须大于 0")


@dataclass(frozen=True, slots=True)
class ChatResult:
    """模型完成一次聊天生成后的标准结果。"""

    message: ChatMessage
    model: str

    def __post_init__(self) -> None:
        """确保结果来自 assistant 角色并包含模型名称。"""
        if self.message.role is not ChatRole.ASSISTANT:
            raise ValueError("聊天结果必须包含 assistant 消息")
        if not self.model.strip():
            raise ValueError("模型名称不能为空")
