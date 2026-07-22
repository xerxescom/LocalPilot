"""大语言模型客户端协议。"""

from collections.abc import Sequence
from typing import Protocol

from localpilot.llm.models import ChatMessage, ChatOptions, ChatResult


class LLMClient(Protocol):
    """ChatService 所依赖的最小模型调用能力。"""

    async def chat(
        self,
        *,
        messages: Sequence[ChatMessage],
        options: ChatOptions,
    ) -> ChatResult:
        """根据消息历史生成下一条 assistant 回复。"""
        ...
