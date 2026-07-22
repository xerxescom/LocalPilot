"""聊天用例编排服务。"""

from collections.abc import Sequence

from localpilot.llm.base import LLMClient
from localpilot.llm.models import ChatMessage, ChatOptions, ChatResult


class ChatService:
    """协调聊天输入与模型客户端，不感知具体模型服务。"""

    def __init__(self, llm_client: LLMClient) -> None:
        """注入满足 LLMClient 协议的模型客户端。"""
        self._llm_client = llm_client

    async def chat(
        self,
        messages: Sequence[ChatMessage],
        options: ChatOptions | None = None,
    ) -> ChatResult:
        """校验聊天请求并返回模型生成结果。"""
        if not messages:
            raise ValueError("至少需要一条聊天消息")

        return await self._llm_client.chat(
            messages=tuple(messages),
            options=options or ChatOptions(),
        )
