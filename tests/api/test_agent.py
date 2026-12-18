"""Agent REST 与 SSE 流式接口的 API 契约测试。"""

import json
from http import HTTPStatus
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient
from tests.fakes.llm import FakeToolCallingLLMClient

from localpilot.agent.runner import AgentRunner
from localpilot.agent.trace import TraceLogger
from localpilot.api.dependencies import get_agent_runner
from localpilot.core.config import AgentSettings
from localpilot.llm.models import ChatMessage, ChatResult, ChatRole
from localpilot.llm.tool_models import AssistantToolCalls
from localpilot.main import create_app
from localpilot.tools.executor import ToolExecutor
from localpilot.tools.filesystem.paths import SafePathResolver
from localpilot.tools.filesystem.read import ReadTextFileTool
from localpilot.tools.filesystem.search import SearchFilesTool
from localpilot.tools.models import ToolCall
from localpilot.tools.rag.indexer import LocalBM25Index
from localpilot.tools.rag.search import SearchKnowledgeBaseTool
from localpilot.tools.registry import ToolRegistry


def _create_agent_test_app(
    tmp_path: Path,
    client: FakeToolCallingLLMClient,
) -> FastAPI:
    (tmp_path / "guide.md").write_text(
        "# LocalPilot 指南\n"
        "Agent 模式支持 SSE 流式事件和引用返回。\n",
        encoding="utf-8",
    )
    resolver = SafePathResolver(tmp_path)
    registry = ToolRegistry(
        [
            SearchFilesTool(resolver),
            ReadTextFileTool(resolver),
            SearchKnowledgeBaseTool(LocalBM25Index(resolver)),
        ]
    )
    settings = AgentSettings()
    executor = ToolExecutor(registry)
    runner = AgentRunner(
        llm_client=client,
        registry=registry,
        executor=executor,
        settings=settings,
        trace_logger=TraceLogger(),
        default_model="qwen3:14b",
    )

    application = create_app()
    application.dependency_overrides[get_agent_runner] = lambda: runner
    return application


def test_agent_chat_returns_citations_and_tool_summary(tmp_path: Path) -> None:
    """POST /agent/chat 应返回 Trace ID、工具调用摘要与引用来源。"""
    fake_client = FakeToolCallingLLMClient(
        [
            AssistantToolCalls(
                calls=(
                    ToolCall(
                        call_id="c1",
                        name="search_knowledge_base",
                        arguments={"query": "SSE 流式"},
                    ),
                ),
                model="qwen3:14b",
            ),
            ChatResult(
                message=ChatMessage(
                    ChatRole.ASSISTANT,
                    "Agent 模式支持 SSE 流式事件 [1]。",
                ),
                model="qwen3:14b",
            ),
        ]
    )
    application = _create_agent_test_app(tmp_path, fake_client)

    with TestClient(application) as client:
        response = client.post(
            "/agent/chat",
            json={
                "messages": [
                    {"role": "user", "content": "Agent 模式支持什么？"}
                ]
            },
        )

    assert response.status_code == HTTPStatus.OK
    body = response.json()
    assert body["stop_reason"] == "completed"
    assert body["steps_taken"] == 2
    assert body["trace_id"]
    assert body["message"]["content"] == "Agent 模式支持 SSE 流式事件 [1]。"
    assert len(body["tool_calls"]) == 1
    assert body["tool_calls"][0]["tool_name"] == "search_knowledge_base"
    assert body["tool_calls"][0]["ok"] is True
    assert len(body["citations"]) == 1
    assert body["citations"][0]["source"] == "guide.md"


def test_agent_chat_stream_emits_sse_event_sequence(tmp_path: Path) -> None:
    """POST /agent/chat/stream 应按序输出标准 SSE 事件流。"""
    fake_client = FakeToolCallingLLMClient(
        [
            AssistantToolCalls(
                calls=(
                    ToolCall(
                        call_id="c1",
                        name="search_files",
                        arguments={"query": "guide"},
                    ),
                ),
                model="qwen3:14b",
            ),
            ChatResult(
                message=ChatMessage(
                    ChatRole.ASSISTANT,
                    "已找到 guide.md。",
                ),
                model="qwen3:14b",
            ),
        ]
    )
    application = _create_agent_test_app(tmp_path, fake_client)

    with TestClient(application) as client:
        response = client.post(
            "/agent/chat/stream",
            json={
                "messages": [{"role": "user", "content": "找 guide 文件"}]
            },
        )

    assert response.status_code == HTTPStatus.OK
    assert response.headers["content-type"].startswith("text/event-stream")

    blocks = [
        block.strip()
        for block in response.text.strip().split("\n\n")
        if block.strip()
    ]
    events: list[tuple[str, dict[str, object]]] = []
    for block in blocks:
        event_name = ""
        data_json = ""
        for line in block.splitlines():
            if line.startswith("event:"):
                event_name = line.split(":", maxsplit=1)[1].strip()
            elif line.startswith("data:"):
                data_json = line.split(":", maxsplit=1)[1].strip()
        events.append((event_name, json.loads(data_json)))

    event_types = [name for name, _ in events]
    assert event_types == [
        "run_started",
        "step_started",
        "tool_call",
        "tool_result",
        "step_started",
        "final_answer",
        "run_completed",
    ]
    assert events[-2][1]["content"] == "已找到 guide.md。"
    assert events[-1][1]["stop_reason"] == "completed"
