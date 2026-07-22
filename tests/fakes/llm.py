"""用于隔离模型服务的 LLMClient 测试替代实现。"""

from collections.abc import Sequence
from dataclasses import dataclass

from localpilot.llm.models import ChatMessage, ChatOptions, ChatResult


@dataclass(frozen=True, slots=True)
class RecordedChatCall:
    """Fake 客户端记录的一次调用。"""

    messages: tuple[ChatMessage, ...]
    options: ChatOptions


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
