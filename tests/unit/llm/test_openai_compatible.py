"""OpenAI-compatible 模型适配器测试。"""

import asyncio
import json
from collections.abc import Callable

import httpx2
import pytest
from pydantic import AnyHttpUrl, SecretStr

from localpilot.core.config import LLMSettings
from localpilot.core.exceptions import (
    LLMConnectionError,
    LLMInvalidResponseError,
    LLMTimeoutError,
    LLMUpstreamError,
)
from localpilot.llm.models import (
    ChatMessage,
    ChatOptions,
    ChatResult,
    ChatRole,
)
from localpilot.llm.openai_compatible import OpenAICompatibleLLMClient

TransportHandler = Callable[[httpx2.Request], httpx2.Response]


def _settings() -> LLMSettings:
    """显式覆盖所有字段，避免受到开发者本地配置影响。"""
    return LLMSettings(
        base_url=AnyHttpUrl("http://127.0.0.1:11434/v1/"),
        api_key=SecretStr("test-key"),
        model="qwen3:14b",
        timeout_seconds=10,
    )


async def _chat(
    handler: TransportHandler,
    *,
    options: ChatOptions | None = None,
) -> ChatResult:
    """使用内存传输执行一次聊天调用。"""
    transport = httpx2.MockTransport(handler)
    async with httpx2.AsyncClient(transport=transport) as http_client:
        client = OpenAICompatibleLLMClient(_settings(), http_client=http_client)
        return await client.chat(
            messages=(
                ChatMessage(ChatRole.SYSTEM, "你是 LocalPilot。"),
                ChatMessage(ChatRole.USER, "你好"),
            ),
            options=options or ChatOptions(),
        )


def _success_response() -> httpx2.Response:
    """返回一个符合最小协议的成功响应。"""
    return httpx2.Response(
        200,
        json={
            "model": "qwen3:14b",
            "choices": [
                {
                    "message": {
                        "role": "assistant",
                        "content": "你好，我是 LocalPilot。",
                    }
                }
            ],
        },
    )


def test_chat_maps_request_and_response() -> None:
    """适配器应正确转换完整消息、生成参数和响应。"""

    def handler(request: httpx2.Request) -> httpx2.Response:
        assert str(request.url) == (
            "http://127.0.0.1:11434/v1/chat/completions"
        )
        assert request.headers["authorization"] == "Bearer test-key"
        body = json.loads(request.content)
        assert body == {
            "model": "qwen3:14b",
            "messages": [
                {"role": "system", "content": "你是 LocalPilot。"},
                {"role": "user", "content": "你好"},
            ],
            "stream": False,
            "temperature": 0.7,
            "max_tokens": 256,
        }
        return _success_response()

    result = asyncio.run(
        _chat(handler, options=ChatOptions(temperature=0.7, max_tokens=256))
    )

    assert result.message.role is ChatRole.ASSISTANT
    assert result.message.content == "你好，我是 LocalPilot。"
    assert result.model == "qwen3:14b"


def test_chat_allows_model_override_and_omits_optional_parameters() -> None:
    """单次模型覆盖应生效，未设置的可选参数不应发送。"""

    def handler(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content)
        assert body["model"] == "llama3.1:8b"
        assert "temperature" not in body
        assert "max_tokens" not in body
        return _success_response()

    asyncio.run(_chat(handler, options=ChatOptions(model=" llama3.1:8b ")))


def test_chat_maps_timeout_error() -> None:
    """上游超时应转换为稳定的应用异常。"""

    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("timeout", request=request)

    with pytest.raises(LLMTimeoutError, match="模型生成超时"):
        asyncio.run(_chat(handler))


def test_chat_maps_connection_error() -> None:
    """网络连接失败应与超时错误区分。"""

    def handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("connection refused", request=request)

    with pytest.raises(LLMConnectionError, match="无法连接模型服务"):
        asyncio.run(_chat(handler))


def test_chat_maps_non_success_status() -> None:
    """非成功状态码应保留状态码但不泄露响应正文。"""

    def handler(request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(500, text="secret upstream details")

    with pytest.raises(LLMUpstreamError) as error:
        asyncio.run(_chat(handler))

    assert error.value.status_code == 500
    assert "secret upstream details" not in str(error.value)


@pytest.mark.parametrize(
    "response",
    [
        httpx2.Response(200, content=b"not-json"),
        httpx2.Response(200, json={"model": "qwen3:14b", "choices": []}),
        httpx2.Response(
            200,
            json={
                "model": "qwen3:14b",
                "choices": [
                    {"message": {"role": "assistant", "content": "   "}}
                ],
            },
        ),
    ],
)
def test_chat_rejects_invalid_response(response: httpx2.Response) -> None:
    """无效 JSON、空候选和空回复都不能进入业务层。"""

    def handler(request: httpx2.Request) -> httpx2.Response:
        return response

    with pytest.raises(LLMInvalidResponseError):
        asyncio.run(_chat(handler))
