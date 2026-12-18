"""AgentRunner 状态机、护栏、异常恢复与 Trace 日志单元测试。"""

import asyncio
import json
from pathlib import Path

from pydantic import Field
from tests.fakes.llm import FakeToolCallingLLMClient

from localpilot.agent.models import AgentStopReason
from localpilot.agent.runner import AgentRunner
from localpilot.agent.trace import TraceLogger
from localpilot.core.config import AgentSettings
from localpilot.llm.models import ChatMessage, ChatOptions, ChatResult, ChatRole
from localpilot.llm.tool_models import AssistantToolCalls, ToolResultMessage
from localpilot.tools.executor import ToolExecutor
from localpilot.tools.filesystem.paths import SafePathResolver
from localpilot.tools.filesystem.read import ReadTextFileTool
from localpilot.tools.filesystem.search import SearchFilesTool
from localpilot.tools.models import (
    ToolArguments,
    ToolCall,
    ToolDefinition,
    ToolResult,
    ToolRisk,
)
from localpilot.tools.rag.indexer import LocalBM25Index
from localpilot.tools.rag.search import SearchKnowledgeBaseTool
from localpilot.tools.registry import ToolRegistry


def _build_workspace(tmp_path: Path) -> Path:
    ws = tmp_path / "workspace"
    ws.mkdir()
    (ws / "architecture.md").write_text(
        "# LocalPilot 架构\n"
        "AgentRunner 使用原生 Tool Calling 状态机，支持 SSE 流式推送。\n"
        "所有文件操作由 SafePathResolver 限制在 workspace 根目录内。\n",
        encoding="utf-8",
    )
    return ws


def _build_runner(
    workspace: Path,
    client: FakeToolCallingLLMClient,
    *,
    settings: AgentSettings | None = None,
    extra_tools: tuple[object, ...] = (),
) -> AgentRunner:
    resolver = SafePathResolver(workspace)
    registry = ToolRegistry(
        [
            SearchFilesTool(resolver),
            ReadTextFileTool(resolver),
            SearchKnowledgeBaseTool(LocalBM25Index(resolver)),
        ]
    )
    for extra in extra_tools:
        registry.register(extra)  # type: ignore[arg-type]

    effective_settings = settings or AgentSettings()
    executor = ToolExecutor(
        registry,
        tool_timeout_seconds=effective_settings.tool_timeout_seconds,
        max_output_chars=effective_settings.max_tool_output_chars,
    )
    trace_logger = TraceLogger(effective_settings.trace_log_path)
    return AgentRunner(
        llm_client=client,
        registry=registry,
        executor=executor,
        settings=effective_settings,
        trace_logger=trace_logger,
        default_model="qwen3:14b",
    )


def test_agent_runner_multi_step_rag_citations_and_trace_jsonl(
    tmp_path: Path,
) -> None:
    """多步检索并读取后应收集引用来源，并生成脱敏 Trace JSONL。"""
    ws = _build_workspace(tmp_path)
    trace_file = tmp_path / "logs" / "trace.jsonl"

    client = FakeToolCallingLLMClient(
        [
            AssistantToolCalls(
                calls=(
                    ToolCall(
                        call_id="c1",
                        name="search_knowledge_base",
                        arguments={"query": "SafePathResolver", "top_k": 2},
                    ),
                ),
                model="qwen3:14b",
            ),
            ChatResult(
                message=ChatMessage(
                    ChatRole.ASSISTANT,
                    "由 SafePathResolver 负责路径校验 [1]。",
                ),
                model="qwen3:14b",
            ),
        ]
    )

    runner = _build_runner(
        ws,
        client,
        settings=AgentSettings(trace_log_path=trace_file),
    )
    result = asyncio.run(
        runner.run(
            messages=(ChatMessage(ChatRole.USER, "谁负责路径校验？"),),
            options=ChatOptions(),
        )
    )

    assert result.stop_reason is AgentStopReason.COMPLETED
    assert result.steps_taken == 2
    assert "[1]" in result.answer
    assert len(result.citations) == 1
    assert result.citations[0].source == "architecture.md"
    assert result.citations[0].start_line == 1

    assert trace_file.exists()
    lines = trace_file.read_text(encoding="utf-8").strip().splitlines()
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert record["trace_id"] == result.trace_id
    assert record["stop_reason"] == "completed"
    assert record["citation_count"] == 1
    assert str(ws) not in lines[0]


def test_agent_runner_recovers_from_tool_error(tmp_path: Path) -> None:
    """当工具报错（如越界或文件不存在）时，错误应回传模型实现自恢复。"""
    ws = _build_workspace(tmp_path)
    client = FakeToolCallingLLMClient(
        [
            AssistantToolCalls(
                calls=(
                    ToolCall(
                        call_id="bad-1",
                        name="read_text_file",
                        arguments={"path": "../secret.txt"},
                    ),
                ),
                model="qwen3:14b",
            ),
            AssistantToolCalls(
                calls=(
                    ToolCall(
                        call_id="good-2",
                        name="read_text_file",
                        arguments={"path": "architecture.md"},
                    ),
                ),
                model="qwen3:14b",
            ),
            ChatResult(
                message=ChatMessage(
                    ChatRole.ASSISTANT,
                    "越界路径被拦截后，我已改为读取 architecture.md。",
                ),
                model="qwen3:14b",
            ),
        ]
    )

    runner = _build_runner(ws, client)
    result = asyncio.run(
        runner.run(
            messages=(ChatMessage(ChatRole.USER, "查看架构文档"),),
            options=ChatOptions(),
        )
    )

    assert result.stop_reason is AgentStopReason.COMPLETED
    assert result.steps_taken == 3
    assert len(result.tool_calls) == 2
    assert result.tool_calls[0].ok is False
    assert result.tool_calls[0].error_code == "path_outside_root"
    assert result.tool_calls[1].ok is True

    # 验证第二次 LLM 调用确实收到了带 path_outside_root 的 tool message。
    second_call_messages = client.calls[1].messages
    assert any(
        isinstance(msg, ToolResultMessage) and "path_outside_root" in msg.content
        for msg in second_call_messages
    )


def test_agent_runner_enforces_max_steps_and_error_limit(tmp_path: Path) -> None:
    """持续要求工具应触发 max_steps；连续全失败应触发熔断。"""
    ws = _build_workspace(tmp_path)

    looping_client = FakeToolCallingLLMClient(
        [
            AssistantToolCalls(
                calls=(
                    ToolCall(
                        call_id="c-loop",
                        name="search_files",
                        arguments={"query": "architecture"},
                    ),
                ),
                model="qwen3:14b",
            )
        ]
    )
    runner = _build_runner(
        ws,
        looping_client,
        settings=AgentSettings(max_steps=2, max_consecutive_tool_errors=5),
    )
    max_step_res = asyncio.run(
        runner.run(
            messages=(ChatMessage(ChatRole.USER, "一直搜索"),),
            options=ChatOptions(),
        )
    )
    assert max_step_res.stop_reason is AgentStopReason.MAX_STEPS_REACHED
    assert max_step_res.steps_taken == 2

    failing_tool_client = FakeToolCallingLLMClient(
        [
            AssistantToolCalls(
                calls=(
                    ToolCall(
                        call_id="c-err",
                        name="unknown_tool",
                        arguments={},
                    ),
                ),
                model="qwen3:14b",
            )
        ]
    )
    breaker_runner = _build_runner(
        ws,
        failing_tool_client,
        settings=AgentSettings(max_steps=6, max_consecutive_tool_errors=2),
    )
    breaker_res = asyncio.run(
        breaker_runner.run(
            messages=(ChatMessage(ChatRole.USER, "反复失败"),),
            options=ChatOptions(),
        )
    )
    assert breaker_res.stop_reason is AgentStopReason.TOOL_ERROR_LIMIT
    assert breaker_res.steps_taken == 2


class _EmptySleepArgs(ToolArguments):
    value: str = Field(default="x")


class _SleepTool:
    definition = ToolDefinition(
        name="sleep_tool",
        description="用于触发整体超时的工具。",
        risk=ToolRisk.READ_ONLY,
        arguments_model=_EmptySleepArgs,
    )

    async def execute(
        self,
        *,
        call_id: str,
        arguments: ToolArguments,
    ) -> ToolResult:
        await asyncio.sleep(0.2)
        return ToolResult.succeeded(call_id=call_id, tool_name="sleep_tool")


def test_agent_runner_enforces_total_timeout(tmp_path: Path) -> None:
    """整个 Agent 运行超过 total_timeout_seconds 应及时超时终止。"""
    ws = _build_workspace(tmp_path)
    client = FakeToolCallingLLMClient(
        [
            AssistantToolCalls(
                calls=(
                    ToolCall(call_id="c-slow", name="sleep_tool", arguments={}),
                ),
                model="qwen3:14b",
            )
        ]
    )
    runner = _build_runner(
        ws,
        client,
        settings=AgentSettings(total_timeout_seconds=0.05, tool_timeout_seconds=5.0),
        extra_tools=(_SleepTool(),),
    )
    result = asyncio.run(
        runner.run(
            messages=(ChatMessage(ChatRole.USER, "等待"),),
            options=ChatOptions(),
        )
    )
    assert result.stop_reason is AgentStopReason.TIMED_OUT
