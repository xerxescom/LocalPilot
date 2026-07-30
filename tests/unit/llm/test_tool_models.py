"""LLM 工具调用响应模型的单元测试。"""

import pytest

from localpilot.llm.models import ChatMessage, ChatResult, ChatRole
from localpilot.llm.tool_models import AssistantToolCalls, ToolCallingResult
from localpilot.tools.models import ToolCall


def _tool_call(call_id: str = "call-1") -> ToolCall:
    """创建一个稳定的测试调用。"""

    return ToolCall(
        call_id=call_id,
        name="search_files",
        arguments={"root_id": "workspace", "query": "report"},
    )


def _result_model(result: ToolCallingResult) -> str:
    """证明普通回答和工具调用可以通过同一个联合类型处理。"""

    return result.model


def test_assistant_tool_calls_accepts_empty_content() -> None:
    """模型选择调用工具时，assistant content 允许为空字符串。"""

    result = AssistantToolCalls(
        calls=(_tool_call(),),
        model="qwen3:14b",
        content="",
    )

    assert result.content == ""
    assert _result_model(result) == "qwen3:14b"


def test_tool_calling_result_keeps_existing_chat_result_compatible() -> None:
    """引入工具响应类型不能破坏第一阶段的普通聊天结果。"""

    result = ChatResult(
        message=ChatMessage(role=ChatRole.ASSISTANT, content="你好"),
        model="qwen3:14b",
    )

    assert _result_model(result) == "qwen3:14b"


def test_assistant_tool_calls_requires_at_least_one_call() -> None:
    """工具调用响应如果没有调用项，本身就没有明确语义。"""

    with pytest.raises(ValueError):
        AssistantToolCalls(calls=(), model="qwen3:14b")


def test_assistant_tool_calls_rejects_duplicate_call_ids() -> None:
    """调用 ID 用于关联结果，同一响应内必须唯一。"""

    with pytest.raises(ValueError):
        AssistantToolCalls(
            calls=(_tool_call("call-1"), _tool_call("call-1")),
            model="qwen3:14b",
        )
