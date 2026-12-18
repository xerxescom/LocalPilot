"""结构化脱敏 Agent Trace 模型与 JSONL 记录器。"""

import asyncio
import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from localpilot.agent.models import AgentStopReason

_TRACE_LOGGER = logging.getLogger("localpilot.trace")
_SENSITIVE_KEY_PARTS = ("key", "token", "secret", "password", "auth")
_MAX_ARG_STR_LEN = 200


def sanitize_arguments(arguments: Mapping[str, object]) -> dict[str, object]:
    """脱敏并截断工具参数，避免日志中记录敏感凭证或大段正文。"""
    sanitized: dict[str, object] = {}
    for key, value in arguments.items():
        lower_key = key.lower()
        if any(part in lower_key for part in _SENSITIVE_KEY_PARTS):
            sanitized[key] = "***"
        elif isinstance(value, str):
            if len(value) > _MAX_ARG_STR_LEN:
                sanitized[key] = f"{value[:_MAX_ARG_STR_LEN]}...(truncated)"
            else:
                sanitized[key] = value
        elif isinstance(value, (int, float, bool)) or value is None:
            sanitized[key] = value
        else:
            rendered = str(value)
            sanitized[key] = (
                f"{rendered[:_MAX_ARG_STR_LEN]}...(truncated)"
                if len(rendered) > _MAX_ARG_STR_LEN
                else rendered
            )
    return sanitized


@dataclass(frozen=True, slots=True)
class ToolTraceRecord:
    """单次工具调用的结构化追踪记录。"""

    call_id: str
    tool_name: str
    arguments: dict[str, object]
    ok: bool
    error_code: str | None
    duration_ms: float

    def to_json_dict(self) -> dict[str, object]:
        """转换为可 JSON 序列化的字典。"""
        return {
            "call_id": self.call_id,
            "tool_name": self.tool_name,
            "arguments": self.arguments,
            "ok": self.ok,
            "error_code": self.error_code,
            "duration_ms": self.duration_ms,
        }


@dataclass(frozen=True, slots=True)
class StepTraceRecord:
    """Agent 单步推理与工具执行追踪记录。"""

    step: int
    llm_duration_ms: float
    llm_returned_tools: bool
    tool_calls: tuple[ToolTraceRecord, ...]

    def to_json_dict(self) -> dict[str, object]:
        """转换为可 JSON 序列化的字典。"""
        return {
            "step": self.step,
            "llm_duration_ms": self.llm_duration_ms,
            "llm_returned_tools": self.llm_returned_tools,
            "tool_calls": [item.to_json_dict() for item in self.tool_calls],
        }


@dataclass(frozen=True, slots=True)
class AgentTrace:
    """单次 Agent 运行的完整脱敏 Trace。"""

    trace_id: str
    started_at: str
    finished_at: str
    total_duration_ms: float
    model: str
    stop_reason: AgentStopReason
    steps_taken: int
    citation_count: int
    steps: tuple[StepTraceRecord, ...]

    def to_json_dict(self) -> dict[str, object]:
        """转换为单行 JSON 字典。"""
        return {
            "trace_id": self.trace_id,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "total_duration_ms": self.total_duration_ms,
            "model": self.model,
            "stop_reason": self.stop_reason.value,
            "steps_taken": self.steps_taken,
            "citation_count": self.citation_count,
            "steps": [step.to_json_dict() for step in self.steps],
        }


class TraceLogger:
    """输出单行 JSON Trace 到日志流，并可选追加到 JSONL 文件。"""

    def __init__(self, trace_log_path: Path | None = None) -> None:
        self._trace_log_path = trace_log_path

    async def record(self, trace: AgentTrace) -> None:
        """记录一条脱敏 Trace；文件写入失败不会影响主流程。"""
        line = json.dumps(
            trace.to_json_dict(),
            ensure_ascii=False,
            separators=(",", ":"),
        )
        _TRACE_LOGGER.info("%s", line)

        if self._trace_log_path is not None:
            try:
                await asyncio.to_thread(
                    self._append_jsonl_sync,
                    self._trace_log_path,
                    line,
                )
            except OSError as exc:
                _TRACE_LOGGER.warning(
                    "写入 Trace JSONL 文件失败：error_type=%s",
                    type(exc).__name__,
                )

    @staticmethod
    def _append_jsonl_sync(path: Path, line: str) -> None:
        """在后台线程追加写入一行 JSONL。"""
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as file:
            file.write(f"{line}\n")
