"""LLM Tool Calling 消息与响应领域模型。"""

from dataclasses import dataclass

from localpilot.llm.models import ChatMessage, ChatResult
from localpilot.tools.models import ToolCall


@dataclass(frozen=True, slots=True)
class AssistantToolCalls:
    """assistant 没有最终文本、而是提出一个或多个工具调用。"""

    calls: tuple[ToolCall, ...]
    model: str
    content: str | None = None

    def __post_init__(self) -> None:
        """工具调用不能为空，调用 ID 必须唯一，并保留可选文本。"""
        if not self.calls:
            raise ValueError("assistant 工具调用不能为空")

        call_ids = [call.call_id for call in self.calls]
        if len(call_ids) != len(set(call_ids)):
            raise ValueError("assistant 工具调用 ID 不能重复")

        model = self.model.strip()
        if not model:
            raise ValueError("模型名称不能为空")
        object.__setattr__(self, "model", model)


@dataclass(frozen=True, slots=True)
class ToolResultMessage:
    """工具执行完毕后回传给模型的 tool 角色消息。"""

    call_id: str
    tool_name: str
    content: str

    def __post_init__(self) -> None:
        """确保调用 ID、工具名称和正文均非空白。"""
        call_id = self.call_id.strip()
        tool_name = self.tool_name.strip()
        content = self.content.strip()
        if not call_id:
            raise ValueError("工具调用 ID 不能为空")
        if not tool_name:
            raise ValueError("工具名称不能为空")
        if not content:
            raise ValueError("工具结果内容不能为空")
        object.__setattr__(self, "call_id", call_id)
        object.__setattr__(self, "tool_name", tool_name)
        object.__setattr__(self, "content", content)


type ToolCallingResult = ChatResult | AssistantToolCalls
type ToolConversationMessage = ChatMessage | AssistantToolCalls | ToolResultMessage
