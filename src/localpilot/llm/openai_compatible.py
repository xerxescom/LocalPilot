"""OpenAI-compatible Chat Completions 客户端适配器。"""

from collections.abc import Sequence
from typing import Literal

import httpx2
from pydantic import BaseModel, ValidationError

from localpilot.core.config import LLMSettings
from localpilot.core.exceptions import (
    LLMConnectionError,
    LLMInvalidResponseError,
    LLMTimeoutError,
    LLMUpstreamError,
)
from localpilot.llm.models import ChatMessage, ChatOptions, ChatResult, ChatRole


class _CompletionMessage(BaseModel):
    """上游响应中的 assistant 消息。"""

    role: Literal["assistant"]
    content: str


class _CompletionChoice(BaseModel):
    """上游响应中的单个候选结果。"""

    message: _CompletionMessage


class _ChatCompletionResponse(BaseModel):
    """当前阶段需要解析的最小 Chat Completions 响应。"""

    model: str
    choices: list[_CompletionChoice]


class OpenAICompatibleLLMClient:
    """通过 OpenAI-compatible 协议调用模型服务。"""

    def __init__(
        self,
        settings: LLMSettings,
        http_client: httpx2.AsyncClient | None = None,
    ) -> None:
        """保存模型配置，并复用一个异步 HTTP 连接池。"""
        self._settings = settings
        self._endpoint = (
            f"{str(settings.base_url).rstrip('/')}/chat/completions"
        )
        self._http_client = http_client or httpx2.AsyncClient()
        self._owns_http_client = http_client is None

    async def chat(
        self,
        *,
        messages: Sequence[ChatMessage],
        options: ChatOptions,
    ) -> ChatResult:
        """发送一次非流式聊天请求，并返回与厂商无关的结果。"""
        try:
            response = await self._http_client.post(
                self._endpoint,
                headers={
                    "Authorization": (
                        "Bearer "
                        f"{self._settings.api_key.get_secret_value()}"
                    )
                },
                json=self._build_payload(messages=messages, options=options),
                timeout=self._settings.timeout_seconds,
            )
        except httpx2.TimeoutException as exc:
            raise LLMTimeoutError("模型生成超时") from exc
        except httpx2.RequestError as exc:
            raise LLMConnectionError("无法连接模型服务") from exc

        try:
            response.raise_for_status()
        except httpx2.HTTPStatusError as exc:
            raise LLMUpstreamError(exc.response.status_code) from exc

        completion = self._parse_response(response)
        choice = completion.choices[0]

        try:
            return ChatResult(
                message=ChatMessage(
                    role=ChatRole.ASSISTANT,
                    content=choice.message.content,
                ),
                model=completion.model,
            )
        except ValueError as exc:
            raise LLMInvalidResponseError("模型服务返回了无效聊天结果") from exc

    async def aclose(self) -> None:
        """释放由当前适配器创建的 HTTP 连接池。"""
        if self._owns_http_client:
            await self._http_client.aclose()

    def _build_payload(
        self,
        *,
        messages: Sequence[ChatMessage],
        options: ChatOptions,
    ) -> dict[str, object]:
        """把领域模型转换为 Chat Completions 请求体。"""
        model = options.model.strip() if options.model else self._settings.model
        payload: dict[str, object] = {
            "model": model,
            "messages": [
                {"role": message.role.value, "content": message.content}
                for message in messages
            ],
            "stream": False,
        }

        if options.temperature is not None:
            payload["temperature"] = options.temperature
        if options.max_tokens is not None:
            payload["max_tokens"] = options.max_tokens

        return payload

    @staticmethod
    def _parse_response(response: httpx2.Response) -> _ChatCompletionResponse:
        """解析并校验模型服务响应。"""
        try:
            raw_response: object = response.json()
        except ValueError as exc:
            raise LLMInvalidResponseError("模型服务返回的内容不是有效 JSON") from exc

        try:
            completion = _ChatCompletionResponse.model_validate(raw_response)
        except ValidationError as exc:
            raise LLMInvalidResponseError("模型服务响应结构不符合协议") from exc

        if not completion.choices:
            raise LLMInvalidResponseError("模型服务响应中没有候选结果")

        return completion
