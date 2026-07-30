"""LLM Tool Calling 响应领域模型。"""

from dataclasses import dataclass

from localpilot.llm.models import ChatResult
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


type ToolCallingResult = ChatResult | AssistantToolCalls
