"""ChatService 的单元测试。"""

import asyncio

import pytest
from tests.fakes.llm import FakeLLMClient, RecordedChatCall

from localpilot.llm.models import ChatMessage, ChatOptions, ChatResult, ChatRole
from localpilot.services.chat import ChatService


def _build_result() -> ChatResult:
    """构造测试使用的标准模型结果。"""
    return ChatResult(
        message=ChatMessage(role=ChatRole.ASSISTANT, content="你好，我是 LocalPilot。"),
        model="qwen3:14b",
    )


def test_chat_forwards_messages_with_default_options() -> None:
    """服务应使用默认选项并完整转发消息。"""
    result = _build_result()
    fake_client = FakeLLMClient(result)
    service = ChatService(fake_client)
    messages = (ChatMessage(role=ChatRole.USER, content="你好"),)

    actual = asyncio.run(service.chat(messages))

    assert actual == result
    assert fake_client.calls == [RecordedChatCall(messages, ChatOptions())]


def test_chat_forwards_explicit_options() -> None:
    """服务应把调用方指定的生成选项交给模型客户端。"""
    result = _build_result()
    fake_client = FakeLLMClient(result)
    service = ChatService(fake_client)
    messages = (ChatMessage(role=ChatRole.USER, content="你好"),)
    options = ChatOptions(model="llama3.1:8b", temperature=0.2, max_tokens=128)

    asyncio.run(service.chat(messages, options))

    assert fake_client.calls == [RecordedChatCall(messages, options)]


def test_chat_rejects_empty_message_history() -> None:
    """没有消息时应在调用模型客户端之前失败。"""
    fake_client = FakeLLMClient(_build_result())
    service = ChatService(fake_client)

    with pytest.raises(ValueError, match="至少需要一条聊天消息"):
        asyncio.run(service.chat([]))

    assert fake_client.calls == []
