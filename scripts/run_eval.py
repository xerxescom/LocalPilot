"""LocalPilot Agent MVP 离线/在线评测脚本。

用法：
    python scripts/run_eval.py --mode offline
    python scripts/run_eval.py --mode live
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from localpilot.agent.models import AgentRunResult
from localpilot.agent.runner import AgentRunner
from localpilot.agent.trace import TraceLogger
from localpilot.core.config import AgentSettings, LLMSettings
from localpilot.llm.models import ChatMessage, ChatOptions, ChatResult, ChatRole
from localpilot.llm.openai_compatible import OpenAICompatibleLLMClient
from localpilot.llm.tool_base import ToolCallingLLMClient
from localpilot.llm.tool_models import (
    AssistantToolCalls,
    ToolCallingResult,
    ToolConversationMessage,
)
from localpilot.tools.executor import ToolExecutor
from localpilot.tools.filesystem.paths import SafePathResolver
from localpilot.tools.filesystem.read import ReadTextFileTool
from localpilot.tools.filesystem.search import SearchFilesTool
from localpilot.tools.models import ToolCall, ToolDefinition
from localpilot.tools.rag.indexer import LocalBM25Index
from localpilot.tools.rag.search import SearchKnowledgeBaseTool
from localpilot.tools.registry import ToolRegistry

_REPO_ROOT = Path(__file__).resolve().parent.parent
_DEFAULT_DATASET = _REPO_ROOT / "eval" / "dataset.json"
_DEFAULT_WORKSPACE = _REPO_ROOT / "eval" / "workspace"


class ScriptedEvalClient:
    """在离线模式下按用例剧本驱动真实 AgentRunner 与真实工具链。"""

    def __init__(self, script: list[dict[str, Any]], model: str = "offline-scripted") -> None:
        self._script = list(script)
        self._model = model

    async def chat_with_tools(
        self,
        *,
        messages: Sequence[ToolConversationMessage],
        options: ChatOptions,
        tools: Sequence[ToolDefinition],
    ) -> ToolCallingResult:
        """按顺序返回下一步剧本动作。"""
        _ = messages, options, tools
        if not self._script:
            return ChatResult(
                message=ChatMessage(ChatRole.ASSISTANT, "剧本已耗尽。"),
                model=self._model,
            )

        step_item = (
            self._script.pop(0) if len(self._script) > 1 else self._script[0]
        )
        if step_item["type"] == "final":
            return ChatResult(
                message=ChatMessage(ChatRole.ASSISTANT, str(step_item["content"])),
                model=self._model,
            )

        calls = tuple(
            ToolCall(
                call_id=str(raw_call["id"]),
                name=str(raw_call["name"]),
                arguments=dict(raw_call["arguments"]),
            )
            for raw_call in step_item["calls"]
        )
        return AssistantToolCalls(calls=calls, model=self._model)


@dataclass(frozen=True, slots=True)
class CaseEvalOutcome:
    """单条评测用例的断言结果与指标。"""

    case_id: str
    category: str
    passed: bool
    stop_reason: str
    steps_taken: int
    tool_names: tuple[str, ...]
    error_codes: tuple[str, ...]
    citation_sources: tuple[str, ...]
    duration_ms: float
    failure_reasons: tuple[str, ...]


def _evaluate_result(
    case: dict[str, Any],
    result: AgentRunResult,
) -> CaseEvalOutcome:
    """核对实际运行结果与预期契约。"""
    failure_reasons: list[str] = []

    expected_stop = str(case["expected_stop_reason"])
    if result.stop_reason.value != expected_stop:
        failure_reasons.append(
            f"stop_reason={result.stop_reason.value} != {expected_stop}"
        )

    actual_tools = tuple(item.tool_name for item in result.tool_calls)
    expected_tools = tuple(str(x) for x in case["expected_tools"])
    if actual_tools != expected_tools:
        failure_reasons.append(f"tools={actual_tools} != {expected_tools}")

    actual_error_codes = tuple(
        item.error_code
        for item in result.tool_calls
        if item.error_code is not None
    )
    for expected_code in case["expected_error_codes"]:
        if expected_code not in actual_error_codes:
            failure_reasons.append(f"missing error_code={expected_code}")

    actual_sources = tuple(item.source for item in result.citations)
    for expected_src in case["expected_citation_sources"]:
        if expected_src not in actual_sources:
            failure_reasons.append(f"missing citation={expected_src}")

    for substr in case["expected_answer_substrings"]:
        if substr not in result.answer:
            failure_reasons.append(f"missing answer_substr={substr!r}")

    return CaseEvalOutcome(
        case_id=str(case["id"]),
        category=str(case["category"]),
        passed=not failure_reasons,
        stop_reason=result.stop_reason.value,
        steps_taken=result.steps_taken,
        tool_names=actual_tools,
        error_codes=actual_error_codes,
        citation_sources=actual_sources,
        duration_ms=result.total_duration_ms,
        failure_reasons=tuple(failure_reasons),
    )


def _build_registry(workspace: Path) -> ToolRegistry:
    resolver = SafePathResolver(workspace)
    return ToolRegistry(
        [
            SearchFilesTool(resolver),
            ReadTextFileTool(resolver),
            SearchKnowledgeBaseTool(LocalBM25Index(resolver)),
        ]
    )


async def _run_all_cases(
    *,
    mode: str,
    dataset_path: Path,
    workspace_path: Path,
) -> list[CaseEvalOutcome]:
    cases: list[dict[str, Any]] = json.loads(
        dataset_path.read_text(encoding="utf-8")
    )
    registry = _build_registry(workspace_path)

    with tempfile.TemporaryDirectory() as tmp_dir:
        trace_file = Path(tmp_dir) / "eval-trace.jsonl"
        live_client: OpenAICompatibleLLMClient | None = None
        if mode == "live":
            live_client = OpenAICompatibleLLMClient(LLMSettings())

        outcomes: list[CaseEvalOutcome] = []
        try:
            for case in cases:
                max_steps = int(case.get("max_steps", 5))
                settings = AgentSettings(
                    max_steps=max_steps,
                    trace_log_path=trace_file,
                )
                executor = ToolExecutor(
                    registry,
                    tool_timeout_seconds=settings.tool_timeout_seconds,
                    max_output_chars=settings.max_tool_output_chars,
                )
                client: ToolCallingLLMClient
                default_model: str
                if mode == "live":
                    assert live_client is not None
                    client = live_client
                    default_model = LLMSettings().model
                else:
                    client = ScriptedEvalClient(list(case["script"]))
                    default_model = "offline-scripted"

                runner = AgentRunner(
                    llm_client=client,
                    registry=registry,
                    executor=executor,
                    settings=settings,
                    trace_logger=TraceLogger(trace_file),
                    default_model=default_model,
                )
                result = await runner.run(
                    messages=(ChatMessage(ChatRole.USER, str(case["query"])),),
                    options=ChatOptions(),
                    max_steps_override=max_steps,
                )
                outcomes.append(_evaluate_result(case, result))
        finally:
            if live_client is not None:
                await live_client.aclose()

        return outcomes


def _format_markdown_report(outcomes: list[CaseEvalOutcome], mode: str) -> str:
    total = len(outcomes)
    passed_count = sum(1 for item in outcomes if item.passed)
    avg_steps = (
        round(sum(item.steps_taken for item in outcomes) / total, 2)
        if total
        else 0.0
    )
    latencies = [item.duration_ms for item in outcomes]
    p50_ms = round(statistics.median(latencies), 2) if latencies else 0.0

    lines = [
        f"### Eval Summary ({mode} mode)",
        f"- Total: {passed_count}/{total} passed ({(passed_count / total * 100):.1f}%)",
        f"- Avg steps: {avg_steps}",
        f"- Median latency (P50): {p50_ms} ms",
        "",
        "| 用例 ID | 维度 | 工具链 | 终止原因 | 步数 | 耗时 (ms) | 结果 |",
        "|---|---|---|---|---:|---:|---|",
    ]
    for item in outcomes:
        tools_text = " -> ".join(item.tool_names) if item.tool_names else "无 (直答)"
        status_text = "PASS" if item.passed else f"FAIL ({'; '.join(item.failure_reasons)})"
        lines.append(
            f"| `{item.case_id}` | {item.category} | {tools_text} | "
            f"`{item.stop_reason}` | {item.steps_taken} | {item.duration_ms:.2f} | {status_text} |"
        )
    return "\n".join(lines)


def main() -> int:
    """脚本入口。"""
    parser = argparse.ArgumentParser(description="运行 LocalPilot Agent Eval")
    parser.add_argument(
        "--mode",
        choices=("offline", "live"),
        default="offline",
        help="offline 使用确定性脚本驱动真实工具链；live 连接本地 Ollama。",
    )
    parser.add_argument(
        "--dataset",
        type=Path,
        default=_DEFAULT_DATASET,
        help="评测数据集 JSON 路径。",
    )
    parser.add_argument(
        "--workspace",
        type=Path,
        default=_DEFAULT_WORKSPACE,
        help="评测样本工作区路径。",
    )
    args = parser.parse_args()

    outcomes = asyncio.run(
        _run_all_cases(
            mode=args.mode,
            dataset_path=args.dataset,
            workspace_path=args.workspace,
        )
    )
    print(_format_markdown_report(outcomes, args.mode))
    return 0 if all(item.passed for item in outcomes) else 1


if __name__ == "__main__":
    sys.exit(main())
