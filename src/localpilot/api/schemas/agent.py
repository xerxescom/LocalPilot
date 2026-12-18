"""Agent 接口的请求和响应契约。"""

from typing import Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from localpilot.agent.models import (
    AgentRunResult,
    AgentStopReason,
    AgentToolCallSummary,
    Citation,
)
from localpilot.api.schemas.chat import (
    MAX_MESSAGES,
    MAX_OUTPUT_TOKENS,
    MAX_TOTAL_CONTENT_LENGTH,
    ChatMessageRequest,
    ChatMessageResponse,
)
from localpilot.llm.models import ChatMessage, ChatOptions


class _StrictAPIModel(BaseModel):
    """禁止未知字段，尽早暴露调用方拼写错误。"""

    model_config = ConfigDict(extra="forbid")


class AgentChatRequest(_StrictAPIModel):
    """一次 Agent 对话请求（支持工具调用与知识库检索）。"""

    messages: list[ChatMessageRequest] = Field(
        min_length=1,
        max_length=MAX_MESSAGES,
        description="完整聊天历史，至少包含一条消息。",
    )
    model: str | None = Field(
        default=None,
        max_length=200,
        description="可选的单次模型覆盖。省略时使用服务端 LOCALPILOT_LLM_MODEL 配置。",
    )
    temperature: float | None = Field(
        default=None,
        ge=0,
        le=2,
        description="采样温度。省略时不发送该字段，由模型服务使用默认值。",
    )
    max_tokens: int | None = Field(
        default=None,
        ge=1,
        le=MAX_OUTPUT_TOKENS,
        description="单次模型调用的最大生成 token 数。",
    )
    max_steps: int | None = Field(
        default=None,
        ge=1,
        le=20,
        description="可选的单次 Agent 最大步数覆盖（1 到 20）。",
    )

    @field_validator("model")
    @classmethod
    def validate_model(cls, value: str | None) -> str | None:
        """清理可选模型名称，拒绝空字符串覆盖。"""
        if value is None:
            return None
        model = value.strip()
        if not model:
            raise ValueError("模型名称不能为空")
        return model

    @model_validator(mode="after")
    def validate_total_content_length(self) -> Self:
        """限制整段历史大小，避免多条消息组合成超大请求。"""
        total_length = sum(len(message.content) for message in self.messages)
        if total_length > MAX_TOTAL_CONTENT_LENGTH:
            raise ValueError(
                f"消息历史总长度不能超过 {MAX_TOTAL_CONTENT_LENGTH} 个字符"
            )
        return self

    def to_domain_messages(self) -> tuple[ChatMessage, ...]:
        """转换为领域消息序列。"""
        return tuple(message.to_domain() for message in self.messages)

    def to_domain_options(self) -> ChatOptions:
        """转换为领域生成参数。"""
        return ChatOptions(
            model=self.model,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
        )


class AgentCitationResponse(_StrictAPIModel):
    """返回给客户端的知识库引用来源。"""

    citation_id: str
    source: str
    start_line: int
    end_line: int
    snippet: str

    @classmethod
    def from_domain(cls, citation: Citation) -> Self:
        """从领域 Citation 构造响应对象。"""
        return cls(
            citation_id=citation.citation_id,
            source=citation.source,
            start_line=citation.start_line,
            end_line=citation.end_line,
            snippet=citation.snippet,
        )


class AgentToolCallSummaryResponse(_StrictAPIModel):
    """单次工具调用的执行摘要。"""

    step: int
    call_id: str
    tool_name: str
    ok: bool
    error_code: str | None = None
    duration_ms: float

    @classmethod
    def from_domain(cls, summary: AgentToolCallSummary) -> Self:
        """从领域工具调用摘要构造响应对象。"""
        return cls(
            step=summary.step,
            call_id=summary.call_id,
            tool_name=summary.tool_name,
            ok=summary.ok,
            error_code=summary.error_code,
            duration_ms=summary.duration_ms,
        )


class AgentChatResponse(_StrictAPIModel):
    """非流式 Agent 运行的完整聚合响应。"""

    trace_id: str
    stop_reason: Literal[
        "completed",
        "max_steps_reached",
        "timed_out",
        "tool_error_limit",
        "llm_error",
    ]
    message: ChatMessageResponse
    model: str
    steps_taken: int
    total_duration_ms: float
    citations: list[AgentCitationResponse]
    tool_calls: list[AgentToolCallSummaryResponse]

    @classmethod
    def from_domain(cls, result: AgentRunResult) -> Self:
        """从 AgentRunResult 构造稳定的 HTTP 响应。"""
        reason_value = _map_stop_reason(result.stop_reason)
        return cls(
            trace_id=result.trace_id,
            stop_reason=reason_value,
            message=ChatMessageResponse(content=result.answer),
            model=result.model,
            steps_taken=result.steps_taken,
            total_duration_ms=result.total_duration_ms,
            citations=[
                AgentCitationResponse.from_domain(item)
                for item in result.citations
            ],
            tool_calls=[
                AgentToolCallSummaryResponse.from_domain(item)
                for item in result.tool_calls
            ],
        )


def _map_stop_reason(
    reason: AgentStopReason,
) -> Literal[
    "completed",
    "max_steps_reached",
    "timed_out",
    "tool_error_limit",
    "llm_error",
]:
    """显式窄化枚举值以满足严格类型校验。"""
    if reason is AgentStopReason.COMPLETED:
        return "completed"
    if reason is AgentStopReason.MAX_STEPS_REACHED:
        return "max_steps_reached"
    if reason is AgentStopReason.TIMED_OUT:
        return "timed_out"
    if reason is AgentStopReason.TOOL_ERROR_LIMIT:
        return "tool_error_limit"
    return "llm_error"
