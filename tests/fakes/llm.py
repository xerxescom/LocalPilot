"""用于隔离模型服务的 LLMClient 与 ToolCallingLLMClient 测试替代实现。"""

from collections.abc import Sequence
from dataclasses import dataclass

from localpilot.llm.models import ChatMessage, ChatOptions, ChatResult
from localpilot.llm.tool_models import ToolCallingResult, ToolConversationMessage
from localpilot.tools.models import ToolDefinition


@dataclass(frozen=True, slots=True)
class RecordedChatCall:
    """Fake 客户端记录的一次纯聊天调用。"""

    messages: tuple[ChatMessage, ...]
    options: ChatOptions


@dataclass(frozen=True, slots=True)
class RecordedToolChatCall:
    """Fake 客户端记录的一次 Tool Calling 调用。"""

    messages: tuple[ToolConversationMessage, ...]
    options: ChatOptions
    tools: tuple[ToolDefinition, ...]


class FakeLLMClient:
    """返回预设结果并记录调用参数的模型客户端。"""

    def __init__(self, result: ChatResult) -> None:
        """设置每次聊天调用需要返回的结果。"""
        self._result = result
        self.calls: list[RecordedChatCall] = []

    async def chat(
        self,
        *,
        messages: Sequence[ChatMessage],
        options: ChatOptions,
    ) -> ChatResult:
        """记录调用参数并返回预设结果。"""
        self.calls.append(RecordedChatCall(tuple(messages), options))
        return self._result


class FailingLLMClient:
    """始终抛出预设异常，用于验证应用的错误边界。"""

    def __init__(self, error: Exception) -> None:
        """保存本次调用需要模拟的故障。"""
        self._error = error

    async def chat(
        self,
        *,
        messages: Sequence[ChatMessage],
        options: ChatOptions,
    ) -> ChatResult:
        """忽略输入并模拟模型客户端调用失败。"""
        raise self._error


class FakeToolCallingLLMClient:
    """按预设剧本依次返回文本、工具调用或抛出异常，用于确定性测试 Agent。"""

    def __init__(
        self,
        scripted_responses: Sequence[ToolCallingResult | Exception],
    ) -> None:
        self._responses: list[ToolCallingResult | Exception] = list(
            scripted_responses
        )
        self.calls: list[RecordedToolChatCall] = []

    async def chat_with_tools(
        self,
        *,
        messages: Sequence[ToolConversationMessage],
        options: ChatOptions,
        tools: Sequence[ToolDefinition],
    ) -> ToolCallingResult:
        """记录调用并返回下一条预设响应；超出剧本则循环复用最后一条。"""
        self.calls.append(
            RecordedToolChatCall(
                messages=tuple(messages),
                options=options,
                tools=tuple(tools),
            )
        )
        if not self._responses:
            raise RuntimeError("FakeToolCallingLLMClient 未配置任何响应")

        item = (
            self._responses.pop(0)
            if len(self._responses) > 1
            else self._responses[0]
        )
        if isinstance(item, Exception):
            raise item
        return item
