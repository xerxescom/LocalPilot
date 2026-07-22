"""聊天领域模型的单元测试。"""

import pytest

from localpilot.llm.models import ChatMessage, ChatOptions, ChatResult, ChatRole


@pytest.mark.parametrize("content", ["", "   "])
def test_chat_message_rejects_blank_content(content: str) -> None:
    """空白内容不能构成有效聊天消息。"""
    with pytest.raises(ValueError, match="消息内容不能为空"):
        ChatMessage(role=ChatRole.USER, content=content)


@pytest.mark.parametrize("temperature", [-0.1, 2.1])
def test_chat_options_rejects_invalid_temperature(temperature: float) -> None:
    """temperature 必须位于通用协议允许的范围内。"""
    with pytest.raises(ValueError, match="temperature 必须在 0 到 2 之间"):
        ChatOptions(temperature=temperature)


@pytest.mark.parametrize("max_tokens", [0, -1])
def test_chat_options_rejects_non_positive_max_tokens(max_tokens: int) -> None:
    """最大生成 token 数必须为正整数。"""
    with pytest.raises(ValueError, match="max_tokens 必须大于 0"):
        ChatOptions(max_tokens=max_tokens)


def test_chat_result_requires_assistant_message() -> None:
    """模型结果必须封装 assistant 回复。"""
    message = ChatMessage(role=ChatRole.USER, content="你好")

    with pytest.raises(ValueError, match="assistant"):
        ChatResult(message=message, model="qwen3:14b")
