"""聊天接口的 API 契约测试。"""

from http import HTTPStatus

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.fakes.llm import FailingLLMClient, FakeLLMClient, RecordedChatCall

from localpilot.api.dependencies import get_chat_service
from localpilot.core.exceptions import (
    LLMConnectionError,
    LLMInvalidResponseError,
    LLMTimeoutError,
    LLMUpstreamError,
)
from localpilot.llm.base import LLMClient
from localpilot.llm.models import ChatMessage, ChatOptions, ChatResult, ChatRole
from localpilot.main import create_app
from localpilot.services.chat import ChatService


def _result() -> ChatResult:
    """构造 API 测试使用的标准模型结果。"""
    return ChatResult(
        message=ChatMessage(ChatRole.ASSISTANT, "你好，我是 LocalPilot。"),
        model="qwen3:14b",
    )


def _create_test_app(llm_client: LLMClient) -> FastAPI:
    """创建应用并用测试客户端替换真实模型依赖。"""
    application = create_app()
    service = ChatService(llm_client)

    def override_chat_service() -> ChatService:
        """让请求使用当前测试专属的 ChatService。"""
        return service

    # 覆盖依赖比修改全局对象更安全：每个测试拥有独立服务实例，也不会
    # 发起真实网络请求。应用 lifespan 本身仍会被执行和验证。
    application.dependency_overrides[get_chat_service] = override_chat_service
    return application


def test_chat_returns_assistant_message_and_forwards_options() -> None:
    """合法请求应转换为领域对象并返回稳定响应。"""
    fake_client = FakeLLMClient(_result())
    application = _create_test_app(fake_client)

    with TestClient(application) as client:
        response = client.post(
            "/chat",
            json={
                "messages": [
                    {"role": "system", "content": "你是 LocalPilot。"},
                    {"role": "user", "content": "你好"},
                ],
                "model": " llama3.1:8b ",
                "temperature": 0.2,
                "max_tokens": 128,
            },
        )

    assert response.status_code == HTTPStatus.OK
    assert response.json() == {
        "message": {
            "role": "assistant",
            "content": "你好，我是 LocalPilot。",
        },
        "model": "qwen3:14b",
    }
    assert fake_client.calls == [
        RecordedChatCall(
            messages=(
                ChatMessage(ChatRole.SYSTEM, "你是 LocalPilot。"),
                ChatMessage(ChatRole.USER, "你好"),
            ),
            options=ChatOptions(
                model="llama3.1:8b",
                temperature=0.2,
                max_tokens=128,
            ),
        )
    ]


def test_chat_openapi_explains_defaults_and_provides_examples() -> None:
    """OpenAPI 应区分省略字段与显式覆盖，避免把示例误认为默认值。"""
    schema = create_app().openapi()
    chat_operation = schema["paths"]["/chat"]["post"]
    media_type = chat_operation["requestBody"]["content"]["application/json"]
    examples = media_type["examples"]
    chat_schema = schema["components"]["schemas"]["ChatRequest"]

    assert examples["server_defaults"]["value"] == {
        "messages": [
            {
                "role": "user",
                "content": "请用一句话介绍 LocalPilot。",
            }
        ]
    }
    assert examples["override_generation_options"]["value"]["model"] == "qwen3:14b"
    assert "LOCALPILOT_LLM_MODEL" in (
        chat_schema["properties"]["model"]["description"]
    )
    assert "模型服务使用默认值" in (
        chat_schema["properties"]["temperature"]["description"]
    )
    assert "模型服务使用默认值" in (
        chat_schema["properties"]["max_tokens"]["description"]
    )


@pytest.mark.parametrize(
    "payload",
    [
        {"messages": []},
        {"messages": [{"role": "user", "content": "   "}]},
        {"messages": [{"role": "unknown", "content": "你好"}]},
        {"messages": [{"role": "user", "content": "你好"}], "model": " "},
        {"messages": [{"role": "user", "content": "你好"}], "temperature": 2.1},
        {"messages": [{"role": "user", "content": "你好"}], "max_tokens": 8193},
        {"messages": [{"role": "user", "content": "你好"}], "unexpected": True},
    ],
)
def test_chat_rejects_invalid_request(payload: dict[str, object]) -> None:
    """不合法输入应在调用 ChatService 之前返回 422。"""
    fake_client = FakeLLMClient(_result())
    application = _create_test_app(fake_client)

    with TestClient(application) as client:
        response = client.post("/chat", json=payload)

    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert fake_client.calls == []


def test_chat_rejects_oversized_combined_history() -> None:
    """单条消息都合法时，组合后的超大历史仍应被拒绝。"""
    fake_client = FakeLLMClient(_result())
    application = _create_test_app(fake_client)
    messages = [{"role": "user", "content": "a" * 8_000} for _ in range(5)]

    with TestClient(application) as client:
        response = client.post("/chat", json={"messages": messages})

    assert response.status_code == HTTPStatus.UNPROCESSABLE_ENTITY
    assert fake_client.calls == []


@pytest.mark.parametrize(
    ("error", "expected_status", "expected_detail"),
    [
        (
            LLMConnectionError("connection refused"),
            HTTPStatus.SERVICE_UNAVAILABLE,
            "模型服务不可用",
        ),
        (
            LLMTimeoutError("timeout"),
            HTTPStatus.GATEWAY_TIMEOUT,
            "模型生成超时",
        ),
        (
            LLMUpstreamError(500),
            HTTPStatus.BAD_GATEWAY,
            "模型服务返回异常",
        ),
        (
            LLMInvalidResponseError("invalid response"),
            HTTPStatus.BAD_GATEWAY,
            "模型服务返回异常",
        ),
    ],
)
def test_chat_maps_model_errors(
    error: Exception,
    expected_status: HTTPStatus,
    expected_detail: str,
) -> None:
    """模型故障应转换为稳定状态码，并隐藏内部错误文本。"""
    application = _create_test_app(FailingLLMClient(error))

    with TestClient(application) as client:
        response = client.post(
            "/chat",
            json={"messages": [{"role": "user", "content": "你好"}]},
        )

    assert response.status_code == expected_status
    assert response.json() == {"detail": expected_detail}
    assert str(error) not in response.text
