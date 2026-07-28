"""聊天接口的请求和响应契约。"""

from typing import Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from localpilot.llm.models import ChatMessage, ChatOptions, ChatResult, ChatRole

# 字符数只能作为 token 数量的近似保护，不能替代模型 tokenizer。
# MVP 先防止明显过大的请求；后续接入模型 tokenizer 后再做精确预算。
MAX_MESSAGES = 64
MAX_MESSAGE_CONTENT_LENGTH = 8_000
MAX_TOTAL_CONTENT_LENGTH = 32_000
MAX_OUTPUT_TOKENS = 8_192


class _StrictAPIModel(BaseModel):
    """禁止未知字段，尽早暴露前端字段拼写错误。"""

    model_config = ConfigDict(extra="forbid")


class ChatMessageRequest(_StrictAPIModel):
    """客户端提交的一条聊天历史消息。"""

    role: ChatRole
    content: str = Field(max_length=MAX_MESSAGE_CONTENT_LENGTH)

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        """拒绝空白消息，同时保留有效内容原有的格式。"""
        if not value.strip():
            raise ValueError("消息内容不能为空")
        return value

    def to_domain(self) -> ChatMessage:
        """转换为不依赖 FastAPI/Pydantic 的领域消息。"""
        return ChatMessage(role=self.role, content=self.content)


class ChatRequest(_StrictAPIModel):
    """一次非流式聊天请求。"""

    messages: list[ChatMessageRequest] = Field(
        min_length=1,
        max_length=MAX_MESSAGES,
        description="完整聊天历史，至少包含一条消息。",
    )
    model: str | None = Field(
        default=None,
        max_length=200,
        description=(
            "可选的单次模型覆盖。省略时使用服务端 "
            "LOCALPILOT_LLM_MODEL 配置。"
        ),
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
        description=(
            "本次调用的最大生成 token 数。省略时不发送该字段，"
            "由模型服务使用默认值。"
        ),
    )

    @field_validator("model")
    @classmethod
    def validate_model(cls, value: str | None) -> str | None:
        """清理可选模型名称，避免把空字符串当作有效覆盖值。"""
        if value is None:
            return None
        model = value.strip()
        if not model:
            raise ValueError("模型名称不能为空")
        return model

    @model_validator(mode="after")
    def validate_total_content_length(self) -> Self:
        """限制整段历史大小，避免多条合法消息组合成超大请求。"""
        total_length = sum(len(message.content) for message in self.messages)
        if total_length > MAX_TOTAL_CONTENT_LENGTH:
            raise ValueError(
                f"消息历史总长度不能超过 {MAX_TOTAL_CONTENT_LENGTH} 个字符"
            )
        return self

    def to_domain_messages(self) -> tuple[ChatMessage, ...]:
        """把 API 消息列表转换为不可变的领域消息序列。"""
        return tuple(message.to_domain() for message in self.messages)

    def to_domain_options(self) -> ChatOptions:
        """把 API 生成参数转换为与上游协议无关的领域选项。"""
        return ChatOptions(
            model=self.model,
            temperature=self.temperature,
            max_tokens=self.max_tokens,
        )


class ChatMessageResponse(_StrictAPIModel):
    """返回给客户端的一条模型消息。"""

    # ChatResult 已保证模型输出一定来自 assistant。这里继续收窄为 Literal，
    # 让生成的 OpenAPI 文档也能准确表达，而不是展示三个可选角色。
    role: Literal["assistant"] = "assistant"
    content: str


class ChatResponse(_StrictAPIModel):
    """一次非流式聊天的完整响应。"""

    message: ChatMessageResponse
    model: str

    @classmethod
    def from_domain(cls, result: ChatResult) -> Self:
        """从领域结果创建稳定的 HTTP 响应模型。"""
        return cls(
            message=ChatMessageResponse(
                content=result.message.content,
            ),
            model=result.model,
        )
