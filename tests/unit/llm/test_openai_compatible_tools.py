"""OpenAI-compatible Tool Calling 协议适配器单元测试。"""

import asyncio
import json

import httpx2
from pydantic import AnyHttpUrl, Field, SecretStr

from localpilot.core.config import LLMSettings
from localpilot.llm.models import ChatMessage, ChatOptions, ChatResult, ChatRole
from localpilot.llm.openai_compatible import OpenAICompatibleLLMClient
from localpilot.llm.tool_models import (
    AssistantToolCalls,
    ToolCallingResult,
    ToolResultMessage,
)
from localpilot.tools.models import (
    ToolArguments,
    ToolCall,
    ToolDefinition,
    ToolRisk,
)


class _DummyArgs(ToolArguments):
    query: str = Field(min_length=1)


def _settings() -> LLMSettings:
    return LLMSettings(
        base_url=AnyHttpUrl("http://127.0.0.1:11434/v1"),
        api_key=SecretStr("test-key"),
        model="qwen3:14b",
        timeout_seconds=10,
    )


def _tool_def() -> ToolDefinition:
    return ToolDefinition(
        name="search_knowledge_base",
        description="检索本地知识库。",
        risk=ToolRisk.READ_ONLY,
        arguments_model=_DummyArgs,
    )


def test_chat_with_tools_serializes_tools_and_parses_tool_calls() -> None:
    """空 content + tool_calls 应正确解析为 AssistantToolCalls。"""

    def handler(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        assert body["tool_choice"] == "auto"
        assert body["tools"][0]["function"]["name"] == "search_knowledge_base"
        assert body["messages"][1]["role"] == "assistant"
        assert body["messages"][2]["role"] == "tool"
        assert body["messages"][2]["tool_call_id"] == "call-0"
        return httpx2.Response(
            200,
            json={
                "model": "qwen3:14b",
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "",
                            "tool_calls": [
                                {
                                    "id": "call-1",
                                    "type": "function",
                                    "function": {
                                        "name": "search_knowledge_base",
                                        "arguments": '{"query":"Docker"}',
                                    },
                                }
                            ],
                        }
                    }
                ],
            },
        )

    async def run() -> ToolCallingResult:
        transport = httpx2.MockTransport(handler)
        async with httpx2.AsyncClient(transport=transport) as http_client:
            client = OpenAICompatibleLLMClient(_settings(), http_client=http_client)
            return await client.chat_with_tools(
                messages=(
                    ChatMessage(ChatRole.USER, "Docker 怎么运行？"),
                    AssistantToolCalls(
                        calls=(
                            ToolCall(
                                call_id="call-0",
                                name="search_knowledge_base",
                                arguments={"query": "old"},
                            ),
                        ),
                        model="qwen3:14b",
                    ),
                    ToolResultMessage(
                        call_id="call-0",
                        tool_name="search_knowledge_base",
                        content='{"ok":true,"data":{}}',
                    ),
                ),
                options=ChatOptions(),
                tools=(_tool_def(),),
            )

    result = asyncio.run(run())
    assert isinstance(result, AssistantToolCalls)
    assert result.calls[0].name == "search_knowledge_base"
    assert result.calls[0].arguments["query"] == "Docker"


def test_chat_with_tools_marks_malformed_json_arguments_for_recovery() -> None:
    """坏 JSON arguments 不应直接崩溃，而是交给 ToolExecutor 触发模型自修复。"""

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200,
            json={
                "model": "qwen3:14b",
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "tool_calls": [
                                {
                                    "id": "call-bad",
                                    "type": "function",
                                    "function": {
                                        "name": "search_knowledge_base",
                                        "arguments": "{not-valid-json",
                                    },
                                }
                            ],
                        }
                    }
                ],
            },
        )

    async def run() -> ToolCallingResult:
        transport = httpx2.MockTransport(handler)
        async with httpx2.AsyncClient(transport=transport) as http_client:
            client = OpenAICompatibleLLMClient(_settings(), http_client=http_client)
            return await client.chat_with_tools(
                messages=(ChatMessage(ChatRole.USER, "检索"),),
                options=ChatOptions(),
                tools=(_tool_def(),),
            )

    result = asyncio.run(run())
    assert isinstance(result, AssistantToolCalls)
    assert result.calls[0].arguments_error is not None


def test_chat_with_tools_returns_chat_result_when_no_tool_calls() -> None:
    """模型直接作答时应返回标准 ChatResult。"""

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200,
            json={
                "model": "qwen3:14b",
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "这是最终回答。",
                        }
                    }
                ],
            },
        )

    async def run() -> ToolCallingResult:
        transport = httpx2.MockTransport(handler)
        async with httpx2.AsyncClient(transport=transport) as http_client:
            client = OpenAICompatibleLLMClient(_settings(), http_client=http_client)
            return await client.chat_with_tools(
                messages=(ChatMessage(ChatRole.USER, "你好"),),
                options=ChatOptions(),
                tools=(_tool_def(),),
            )

    result = asyncio.run(run())
    assert isinstance(result, ChatResult)
    assert result.message.content == "这是最终回答。"
