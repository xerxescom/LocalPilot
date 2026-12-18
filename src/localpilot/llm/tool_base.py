"""支持 Tool Calling 的大语言模型客户端协议。"""

from collections.abc import Sequence
from typing import Protocol

from localpilot.llm.models import ChatOptions
from localpilot.llm.tool_models import ToolCallingResult, ToolConversationMessage
from localpilot.tools.models import ToolDefinition


class ToolCallingLLMClient(Protocol):
    """AgentRunner 所依赖的 Tool Calling 模型调用能力。"""

    async def chat_with_tools(
        self,
        *,
        messages: Sequence[ToolConversationMessage],
        options: ChatOptions,
        tools: Sequence[ToolDefinition],
    ) -> ToolCallingResult:
        """根据多轮工具会话历史和工具定义生成文本或工具调用意图。"""
        ...
