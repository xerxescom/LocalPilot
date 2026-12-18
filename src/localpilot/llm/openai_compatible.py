"""OpenAI-compatible Chat Completions 客户端适配器。"""

import json
from collections.abc import Sequence
from typing import Literal, cast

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
from localpilot.llm.tool_models import (
    AssistantToolCalls,
    ToolCallingResult,
    ToolConversationMessage,
    ToolResultMessage,
)
from localpilot.tools.models import JsonObject, JsonValue, ToolCall, ToolDefinition


class _CompletionToolCallFunction(BaseModel):
    """上游响应中的单个函数调用描述。"""

    name: str
    arguments: str | dict[str, object]


class _CompletionToolCall(BaseModel):
    """上游响应中的单个 tool_call 项。"""

    id: str
    type: Literal["function"] = "function"
    function: _CompletionToolCallFunction


class _CompletionMessage(BaseModel):
    """上游响应中的 assistant 消息。"""

    role: Literal["assistant"]
    content: str | None = None
    tool_calls: list[_CompletionToolCall] | None = None


class _CompletionChoice(BaseModel):
    """上游响应中的单个候选结果。"""

    message: _CompletionMessage


class _ChatCompletionResponse(BaseModel):
    """当前阶段需要解析的最小 Chat Completions 响应。"""

    model: str
    choices: list[_CompletionChoice]


class OpenAICompatibleLLMClient:
    """通过 OpenAI-compatible 协议调用模型服务（支持纯聊天与 Tool Calling）。"""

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
        completion = await self._post_completion(
            self._build_payload(messages=messages, options=options)
        )
        choice = completion.choices[0]
        if choice.message.content is None:
            raise LLMInvalidResponseError("模型服务返回了无效聊天结果")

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

    async def chat_with_tools(
        self,
        *,
        messages: Sequence[ToolConversationMessage],
        options: ChatOptions,
        tools: Sequence[ToolDefinition],
    ) -> ToolCallingResult:
        """发送带工具定义与多轮工具消息的请求，返回文本或 tool_calls。"""
        payload = self._build_tool_payload(
            messages=messages,
            options=options,
            tools=tools,
        )
        completion = await self._post_completion(payload)
        choice = completion.choices[0]
        message = choice.message

        if message.tool_calls:
            parsed_calls = tuple(
                self._parse_tool_call(raw_call)
                for raw_call in message.tool_calls
            )
            try:
                return AssistantToolCalls(
                    calls=parsed_calls,
                    model=completion.model,
                    content=message.content,
                )
            except ValueError as exc:
                raise LLMInvalidResponseError(
                    "模型服务返回了无效工具调用结果"
                ) from exc

        if message.content is None:
            raise LLMInvalidResponseError("模型服务返回了无效聊天结果")

        try:
            return ChatResult(
                message=ChatMessage(
                    role=ChatRole.ASSISTANT,
                    content=message.content,
                ),
                model=completion.model,
            )
        except ValueError as exc:
            raise LLMInvalidResponseError("模型服务返回了无效聊天结果") from exc

    async def aclose(self) -> None:
        """释放由当前适配器创建的 HTTP 连接池。"""
        if self._owns_http_client:
            await self._http_client.aclose()

    async def _post_completion(
        self,
        payload: dict[str, object],
    ) -> _ChatCompletionResponse:
        """发送 Chat Completions 请求并完成统一异常与结构解析。"""
        try:
            response = await self._http_client.post(
                self._endpoint,
                headers={
                    "Authorization": (
                        "Bearer "
                        f"{self._settings.api_key.get_secret_value()}"
                    )
                },
                json=payload,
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

        return self._parse_response(response)

    def _build_payload(
        self,
        *,
        messages: Sequence[ChatMessage],
        options: ChatOptions,
    ) -> dict[str, object]:
        """把领域模型转换为纯聊天 Chat Completions 请求体。"""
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

    def _build_tool_payload(
        self,
        *,
        messages: Sequence[ToolConversationMessage],
        options: ChatOptions,
        tools: Sequence[ToolDefinition],
    ) -> dict[str, object]:
        """把多轮工具消息与工具白名单转换为 OpenAI-compatible 请求体。"""
        model = options.model.strip() if options.model else self._settings.model
        serialized_messages = [
            self._serialize_tool_message(message) for message in messages
        ]
        payload: dict[str, object] = {
            "model": model,
            "messages": serialized_messages,
            "stream": False,
        }

        if tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.parameters_schema(),
                    },
                }
                for tool in tools
            ]
            payload["tool_choice"] = "auto"

        if options.temperature is not None:
            payload["temperature"] = options.temperature
        if options.max_tokens is not None:
            payload["max_tokens"] = options.max_tokens

        return payload

    @staticmethod
    def _serialize_tool_message(
        message: ToolConversationMessage,
    ) -> dict[str, object]:
        """将内部会话联合消息序列化为 OpenAI-compatible 消息格式。"""
        if isinstance(message, ChatMessage):
            return {
                "role": message.role.value,
                "content": message.content,
            }
        if isinstance(message, AssistantToolCalls):
            return {
                "role": "assistant",
                "content": message.content or "",
                "tool_calls": [
                    {
                        "id": call.call_id,
                        "type": "function",
                        "function": {
                            "name": call.name,
                            "arguments": json.dumps(
                                dict(call.arguments),
                                ensure_ascii=False,
                            ),
                        },
                    }
                    for call in message.calls
                ],
            }
        if isinstance(message, ToolResultMessage):
            return {
                "role": "tool",
                "tool_call_id": message.call_id,
                "name": message.tool_name,
                "content": message.content,
            }
        raise TypeError(f"不支持的工具会话消息类型：{type(message).__name__}")

    @staticmethod
    def _parse_tool_call(raw_call: _CompletionToolCall) -> ToolCall:
        """解析上游 tool_call；若参数 JSON 损坏则保留错误供执行器自恢复。"""
        raw_args = raw_call.function.arguments
        parsed_args: JsonObject = {}
        arguments_error: str | None = None

        if isinstance(raw_args, str):
            try:
                decoded: object = json.loads(raw_args)
            except ValueError:
                arguments_error = "工具参数不是合法的 JSON 字符串"
            else:
                if isinstance(decoded, dict):
                    parsed_args = cast(dict[str, JsonValue], decoded)
                else:
                    arguments_error = "工具参数 JSON 顶层必须是对象"
        else:
            parsed_args = cast(dict[str, JsonValue], raw_args)

        try:
            return ToolCall(
                call_id=raw_call.id,
                name=raw_call.function.name,
                arguments=parsed_args,
                arguments_error=arguments_error,
            )
        except ValueError as exc:
            raise LLMInvalidResponseError("模型服务返回了无效工具调用") from exc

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
