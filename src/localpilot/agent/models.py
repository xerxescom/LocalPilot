"""Agent 状态机领域事件、引用与结果模型。"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Literal


class AgentStopReason(StrEnum):
    """Agent 循环结束原因。"""

    COMPLETED = "completed"
    MAX_STEPS_REACHED = "max_steps_reached"
    TIMED_OUT = "timed_out"
    TOOL_ERROR_LIMIT = "tool_error_limit"
    LLM_ERROR = "llm_error"


@dataclass(frozen=True, slots=True)
class Citation:
    """知识库检索命中的可追溯引用来源。"""

    citation_id: str
    source: str
    start_line: int
    end_line: int
    snippet: str

    def to_payload(self) -> dict[str, object]:
        """转换为可 JSON 序列化的字典。"""
        return {
            "citation_id": self.citation_id,
            "source": self.source,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "snippet": self.snippet,
        }


@dataclass(frozen=True, slots=True)
class AgentToolCallSummary:
    """聚合响应中的单次工具调用摘要。"""

    step: int
    call_id: str
    tool_name: str
    ok: bool
    error_code: str | None
    duration_ms: float


@dataclass(frozen=True, slots=True)
class RunStartedEvent:
    """Agent 运行开始事件。"""

    trace_id: str
    model: str
    max_steps: int
    event_type: Literal["run_started"] = "run_started"

    def to_payload(self) -> dict[str, object]:
        """序列化为 SSE payload。"""
        return {
            "type": self.event_type,
            "trace_id": self.trace_id,
            "model": self.model,
            "max_steps": self.max_steps,
        }


@dataclass(frozen=True, slots=True)
class StepStartedEvent:
    """单步推理开始事件。"""

    trace_id: str
    step: int
    event_type: Literal["step_started"] = "step_started"

    def to_payload(self) -> dict[str, object]:
        """序列化为 SSE payload。"""
        return {
            "type": self.event_type,
            "trace_id": self.trace_id,
            "step": self.step,
        }


@dataclass(frozen=True, slots=True)
class ToolCallEvent:
    """准备执行一次受控工具调用事件。"""

    trace_id: str
    step: int
    call_id: str
    tool_name: str
    arguments: dict[str, object]
    event_type: Literal["tool_call"] = "tool_call"

    def to_payload(self) -> dict[str, object]:
        """序列化为 SSE payload。"""
        return {
            "type": self.event_type,
            "trace_id": self.trace_id,
            "step": self.step,
            "call_id": self.call_id,
            "tool_name": self.tool_name,
            "arguments": self.arguments,
        }


@dataclass(frozen=True, slots=True)
class ToolResultEvent:
    """单次工具调用执行完成事件。"""

    trace_id: str
    step: int
    call_id: str
    tool_name: str
    ok: bool
    error_code: str | None
    duration_ms: float
    summary: str
    event_type: Literal["tool_result"] = "tool_result"

    def to_payload(self) -> dict[str, object]:
        """序列化为 SSE payload。"""
        return {
            "type": self.event_type,
            "trace_id": self.trace_id,
            "step": self.step,
            "call_id": self.call_id,
            "tool_name": self.tool_name,
            "ok": self.ok,
            "error_code": self.error_code,
            "duration_ms": self.duration_ms,
            "summary": self.summary,
        }


@dataclass(frozen=True, slots=True)
class FinalAnswerEvent:
    """模型产出最终文本回答事件。"""

    trace_id: str
    content: str
    model: str
    citations: tuple[Citation, ...]
    event_type: Literal["final_answer"] = "final_answer"

    def to_payload(self) -> dict[str, object]:
        """序列化为 SSE payload。"""
        return {
            "type": self.event_type,
            "trace_id": self.trace_id,
            "content": self.content,
            "model": self.model,
            "citations": [item.to_payload() for item in self.citations],
        }


@dataclass(frozen=True, slots=True)
class RunErrorEvent:
    """Agent 运行期错误或中止提示事件。"""

    trace_id: str
    code: str
    message: str
    event_type: Literal["run_error"] = "run_error"

    def to_payload(self) -> dict[str, object]:
        """序列化为 SSE payload。"""
        return {
            "type": self.event_type,
            "trace_id": self.trace_id,
            "code": self.code,
            "message": self.message,
        }


@dataclass(frozen=True, slots=True)
class RunCompletedEvent:
    """Agent 运行收尾事件（无论成功或中止均会发出）。"""

    trace_id: str
    stop_reason: AgentStopReason
    steps_taken: int
    total_duration_ms: float
    event_type: Literal["run_completed"] = "run_completed"

    def to_payload(self) -> dict[str, object]:
        """序列化为 SSE payload。"""
        return {
            "type": self.event_type,
            "trace_id": self.trace_id,
            "stop_reason": self.stop_reason.value,
            "steps_taken": self.steps_taken,
            "total_duration_ms": self.total_duration_ms,
        }


type AgentEvent = (
    RunStartedEvent
    | StepStartedEvent
    | ToolCallEvent
    | ToolResultEvent
    | FinalAnswerEvent
    | RunErrorEvent
    | RunCompletedEvent
)


@dataclass(frozen=True, slots=True)
class AgentRunResult:
    """非流式 `/agent/chat` 与评测脚本使用的完整运行结果。"""

    trace_id: str
    answer: str
    model: str
    stop_reason: AgentStopReason
    steps_taken: int
    total_duration_ms: float
    citations: tuple[Citation, ...]
    tool_calls: tuple[AgentToolCallSummary, ...]
