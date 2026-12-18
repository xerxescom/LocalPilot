"""原生 Tool Calling Agent 状态机（支持步数上限、总超时、异常自恢复与 SSE）。"""

import asyncio
import time
from collections.abc import AsyncIterator, Mapping, Sequence
from datetime import UTC, datetime
from uuid import uuid4

from localpilot.agent.models import (
    AgentEvent,
    AgentRunResult,
    AgentStopReason,
    AgentToolCallSummary,
    Citation,
    FinalAnswerEvent,
    RunCompletedEvent,
    RunErrorEvent,
    RunStartedEvent,
    StepStartedEvent,
    ToolCallEvent,
    ToolResultEvent,
)
from localpilot.agent.trace import (
    AgentTrace,
    StepTraceRecord,
    ToolTraceRecord,
    TraceLogger,
    sanitize_arguments,
)
from localpilot.core.config import AgentSettings
from localpilot.core.exceptions import LLMError, LLMTimeoutError
from localpilot.llm.models import ChatMessage, ChatOptions, ChatResult, ChatRole
from localpilot.llm.tool_base import ToolCallingLLMClient
from localpilot.llm.tool_models import (
    ToolConversationMessage,
    ToolResultMessage,
)
from localpilot.tools.executor import ToolExecutor, serialize_tool_result
from localpilot.tools.models import ToolCall, ToolErrorCode, ToolResult
from localpilot.tools.registry import ToolRegistry

_DEFAULT_AGENT_SYSTEM_PROMPT = (
    "你是 LocalPilot 本地受控桌面智能助手。\n"
    "1. 需要检索本地工作区文件或知识库事实时，优先调用已注册的工具，"
    "不要凭空编造文件路径或内容。\n"
    "2. 调用 search_knowledge_base 获得证据后，在回答中保留对应的引用编号"
    "（如 [1]、[2]）和来源文件。\n"
    "3. 若工具返回错误，请根据错误码和说明修正参数后重试；"
    "若工具确实不可用或超出权限，请如实向用户说明。"
)

_FALLBACK_MESSAGES: dict[AgentStopReason, str] = {
    AgentStopReason.MAX_STEPS_REACHED: "已达到最大推理步数上限，未能完成最终回答。",
    AgentStopReason.TIMED_OUT: "Agent 执行超时，未能完成全部推理步骤。",
    AgentStopReason.TOOL_ERROR_LIMIT: "工具连续执行失败达到上限，已停止继续尝试。",
    AgentStopReason.LLM_ERROR: "模型服务调用失败，未能生成最终回答。",
}


def _summarize_tool_result(result: ToolResult) -> str:
    """生成给 SSE 前端展示的简短无敏感信息摘要。"""
    if not result.ok:
        assert result.error is not None
        return f"失败 ({result.error.code.value}): {result.error.message}"

    data = result.data or {}
    if result.tool_name == "search_files":
        matches = data.get("matches")
        count = len(matches) if isinstance(matches, list) else 0
        return f"匹配到 {count} 个文件"
    if result.tool_name == "read_text_file":
        path = data.get("path", "")
        start = data.get("start_line", 1)
        end = data.get("end_line", 0)
        return f"读取 {path} 第 {start}-{end} 行"
    if result.tool_name == "search_knowledge_base":
        results = data.get("results")
        count = len(results) if isinstance(results, list) else 0
        return f"命中 {count} 条知识库证据"
    return "工具执行成功"


def _extract_citations(
    result: ToolResult,
    *,
    seen_keys: set[tuple[str, int, int]],
    next_index_start: int,
) -> list[Citation]:
    """从 search_knowledge_base 结果中提取去重后的引用来源。"""
    if not result.ok or result.tool_name != "search_knowledge_base":
        return []
    data = result.data or {}
    raw_results = data.get("results")
    if not isinstance(raw_results, list):
        return []

    extracted: list[Citation] = []
    idx = next_index_start
    for item in raw_results:
        if not isinstance(item, Mapping):
            continue
        source = item.get("source")
        start_line = item.get("start_line")
        end_line = item.get("end_line")
        snippet = item.get("snippet")
        if (
            not isinstance(source, str)
            or not isinstance(start_line, int)
            or not isinstance(end_line, int)
            or not isinstance(snippet, str)
        ):
            continue
        key = (source, start_line, end_line)
        if key in seen_keys:
            continue
        seen_keys.add(key)
        extracted.append(
            Citation(
                citation_id=f"[{idx}]",
                source=source,
                start_line=start_line,
                end_line=end_line,
                snippet=snippet,
            )
        )
        idx += 1
    return extracted


class AgentRunner:
    """协调 ToolCallingLLMClient、ToolRegistry、ToolExecutor 与 TraceLogger。"""

    def __init__(
        self,
        *,
        llm_client: ToolCallingLLMClient,
        registry: ToolRegistry,
        executor: ToolExecutor,
        settings: AgentSettings,
        trace_logger: TraceLogger | None = None,
        default_model: str = "default",
    ) -> None:
        self._llm_client = llm_client
        self._registry = registry
        self._executor = executor
        self._settings = settings
        self._trace_logger = trace_logger or TraceLogger(settings.trace_log_path)
        self._default_model = default_model

    async def run(
        self,
        *,
        messages: Sequence[ChatMessage],
        options: ChatOptions,
        max_steps_override: int | None = None,
    ) -> AgentRunResult:
        """执行完整 Agent 循环并返回聚合结果（模型异常时保留异常边界）。"""
        trace_id = ""
        model = options.model or self._default_model
        answer = ""
        stop_reason = AgentStopReason.COMPLETED
        steps_taken = 0
        total_duration_ms = 0.0
        citations: tuple[Citation, ...] = ()
        tool_calls: list[AgentToolCallSummary] = []
        last_error_code = ""
        last_error_message = ""

        async for event in self.stream_run(
            messages=messages,
            options=options,
            max_steps_override=max_steps_override,
        ):
            if isinstance(event, RunStartedEvent):
                trace_id = event.trace_id
                model = event.model
            elif isinstance(event, StepStartedEvent):
                steps_taken = event.step
            elif isinstance(event, ToolResultEvent):
                tool_calls.append(
                    AgentToolCallSummary(
                        step=event.step,
                        call_id=event.call_id,
                        tool_name=event.tool_name,
                        ok=event.ok,
                        error_code=event.error_code,
                        duration_ms=event.duration_ms,
                    )
                )
            elif isinstance(event, FinalAnswerEvent):
                answer = event.content
                model = event.model
                citations = event.citations
            elif isinstance(event, RunErrorEvent):
                last_error_code = event.code
                last_error_message = event.message
            elif isinstance(event, RunCompletedEvent):
                stop_reason = event.stop_reason
                steps_taken = event.steps_taken
                total_duration_ms = event.total_duration_ms

        if not answer:
            answer = (
                last_error_message
                or _FALLBACK_MESSAGES.get(stop_reason, "Agent 未能生成最终回答。")
            )
            if stop_reason is AgentStopReason.LLM_ERROR and last_error_code:
                answer = f"{answer}（{last_error_code}）"

        return AgentRunResult(
            trace_id=trace_id,
            answer=answer,
            model=model,
            stop_reason=stop_reason,
            steps_taken=steps_taken,
            total_duration_ms=total_duration_ms,
            citations=citations,
            tool_calls=tuple(tool_calls),
        )

    async def stream_run(
        self,
        *,
        messages: Sequence[ChatMessage],
        options: ChatOptions,
        max_steps_override: int | None = None,
    ) -> AsyncIterator[AgentEvent]:
        """以事件流方式运行 Agent Loop，并在结束时落盘脱敏 Trace。"""
        trace_id = uuid4().hex[:16]
        effective_max_steps = (
            max_steps_override
            if max_steps_override is not None
            else self._settings.max_steps
        )
        effective_model = options.model or self._default_model
        started_at = datetime.now(UTC).isoformat()
        run_start_perf = time.perf_counter()

        conversation = self._prepare_conversation(messages)
        step_traces: list[StepTraceRecord] = []
        collected_citations: list[Citation] = []
        seen_citation_keys: set[tuple[str, int, int]] = set()
        remaining_turn_chars = self._settings.max_turn_output_chars
        consecutive_error_steps = 0
        steps_taken = 0
        stop_reason = AgentStopReason.MAX_STEPS_REACHED

        yield RunStartedEvent(
            trace_id=trace_id,
            model=effective_model,
            max_steps=effective_max_steps,
        )

        try:
            async with asyncio.timeout(self._settings.total_timeout_seconds):
                for step in range(1, effective_max_steps + 1):
                    steps_taken = step
                    yield StepStartedEvent(trace_id=trace_id, step=step)

                    llm_start_perf = time.perf_counter()
                    llm_result = await self._llm_client.chat_with_tools(
                        messages=conversation,
                        options=options,
                        tools=self._registry.definitions,
                    )
                    llm_duration_ms = round(
                        (time.perf_counter() - llm_start_perf) * 1000.0,
                        2,
                    )
                    effective_model = llm_result.model

                    if isinstance(llm_result, ChatResult):
                        step_traces.append(
                            StepTraceRecord(
                                step=step,
                                llm_duration_ms=llm_duration_ms,
                                llm_returned_tools=False,
                                tool_calls=(),
                            )
                        )
                        stop_reason = AgentStopReason.COMPLETED
                        yield FinalAnswerEvent(
                            trace_id=trace_id,
                            content=llm_result.message.content,
                            model=llm_result.model,
                            citations=tuple(collected_citations),
                        )
                        break

                    conversation.append(llm_result)
                    step_tool_traces: list[ToolTraceRecord] = []
                    step_all_failed = True
                    max_calls = self._settings.max_tool_calls_per_step

                    for idx, call in enumerate(llm_result.calls):
                        sanitized_args = sanitize_arguments(call.arguments)
                        yield ToolCallEvent(
                            trace_id=trace_id,
                            step=step,
                            call_id=call.call_id,
                            tool_name=call.name,
                            arguments=sanitized_args,
                        )

                        tool_start_perf = time.perf_counter()
                        if idx >= max_calls:
                            result = ToolResult.failed(
                                call_id=call.call_id,
                                tool_name=call.name,
                                code=ToolErrorCode.RESOURCE_LIMIT_EXCEEDED,
                                message=(
                                    f"单步最多允许调用 {max_calls} 个工具，"
                                    "当前调用已被限制"
                                ),
                            )
                        else:
                            result = await self._execute_single_call(call)
                        tool_duration_ms = round(
                            (time.perf_counter() - tool_start_perf) * 1000.0,
                            2,
                        )

                        if result.ok:
                            step_all_failed = False
                            new_citations = _extract_citations(
                                result,
                                seen_keys=seen_citation_keys,
                                next_index_start=len(collected_citations) + 1,
                            )
                            collected_citations.extend(new_citations)

                        budget = min(
                            self._executor.max_output_chars,
                            max(256, remaining_turn_chars),
                        )
                        serialized = serialize_tool_result(
                            result,
                            max_chars=budget,
                        )
                        remaining_turn_chars = max(
                            0,
                            remaining_turn_chars - len(serialized),
                        )

                        conversation.append(
                            ToolResultMessage(
                                call_id=call.call_id,
                                tool_name=call.name,
                                content=serialized,
                            )
                        )

                        error_code = (
                            result.error.code.value
                            if result.error is not None
                            else None
                        )
                        step_tool_traces.append(
                            ToolTraceRecord(
                                call_id=call.call_id,
                                tool_name=call.name,
                                arguments=sanitized_args,
                                ok=result.ok,
                                error_code=error_code,
                                duration_ms=tool_duration_ms,
                            )
                        )
                        yield ToolResultEvent(
                            trace_id=trace_id,
                            step=step,
                            call_id=call.call_id,
                            tool_name=call.name,
                            ok=result.ok,
                            error_code=error_code,
                            duration_ms=tool_duration_ms,
                            summary=_summarize_tool_result(result),
                        )

                    step_traces.append(
                        StepTraceRecord(
                            step=step,
                            llm_duration_ms=llm_duration_ms,
                            llm_returned_tools=True,
                            tool_calls=tuple(step_tool_traces),
                        )
                    )

                    if step_all_failed:
                        consecutive_error_steps += 1
                    else:
                        consecutive_error_steps = 0

                    if (
                        consecutive_error_steps
                        >= self._settings.max_consecutive_tool_errors
                    ):
                        stop_reason = AgentStopReason.TOOL_ERROR_LIMIT
                        yield RunErrorEvent(
                            trace_id=trace_id,
                            code=AgentStopReason.TOOL_ERROR_LIMIT.value,
                            message=_FALLBACK_MESSAGES[
                                AgentStopReason.TOOL_ERROR_LIMIT
                            ],
                        )
                        break
                else:
                    stop_reason = AgentStopReason.MAX_STEPS_REACHED
                    yield RunErrorEvent(
                        trace_id=trace_id,
                        code=AgentStopReason.MAX_STEPS_REACHED.value,
                        message=_FALLBACK_MESSAGES[
                            AgentStopReason.MAX_STEPS_REACHED
                        ],
                    )
        except TimeoutError:
            stop_reason = AgentStopReason.TIMED_OUT
            yield RunErrorEvent(
                trace_id=trace_id,
                code=AgentStopReason.TIMED_OUT.value,
                message=_FALLBACK_MESSAGES[AgentStopReason.TIMED_OUT],
            )
        except LLMTimeoutError:
            stop_reason = AgentStopReason.TIMED_OUT
            yield RunErrorEvent(
                trace_id=trace_id,
                code=AgentStopReason.TIMED_OUT.value,
                message="模型响应超时",
            )
        except LLMError as exc:
            stop_reason = AgentStopReason.LLM_ERROR
            yield RunErrorEvent(
                trace_id=trace_id,
                code=type(exc).__name__,
                message="模型服务调用失败",
            )
        finally:
            total_duration_ms = round(
                (time.perf_counter() - run_start_perf) * 1000.0,
                2,
            )
            trace = AgentTrace(
                trace_id=trace_id,
                started_at=started_at,
                finished_at=datetime.now(UTC).isoformat(),
                total_duration_ms=total_duration_ms,
                model=effective_model,
                stop_reason=stop_reason,
                steps_taken=steps_taken,
                citation_count=len(collected_citations),
                steps=tuple(step_traces),
            )
            await self._trace_logger.record(trace)
            yield RunCompletedEvent(
                trace_id=trace_id,
                stop_reason=stop_reason,
                steps_taken=steps_taken,
                total_duration_ms=total_duration_ms,
            )

    async def _execute_single_call(self, call: ToolCall) -> ToolResult:
        """委托 ToolExecutor 执行单个工具调用。"""
        return await self._executor.execute(call)

    @staticmethod
    def _prepare_conversation(
        messages: Sequence[ChatMessage],
    ) -> list[ToolConversationMessage]:
        """若调用方未显式传入 system 消息，则自动前置默认 Agent 指令。"""
        has_system = any(msg.role is ChatRole.SYSTEM for msg in messages)
        if has_system:
            return list(messages)
        return [
            ChatMessage(role=ChatRole.SYSTEM, content=_DEFAULT_AGENT_SYSTEM_PROMPT),
            *messages,
        ]
