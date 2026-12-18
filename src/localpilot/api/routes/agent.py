"""Agent 多步工具调用与 SSE 流式接口。"""

import json
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse

from localpilot.agent.runner import AgentRunner
from localpilot.api.dependencies import get_agent_runner
from localpilot.api.schemas.agent import AgentChatRequest, AgentChatResponse

router = APIRouter(prefix="/agent", tags=["agent"])


@router.post(
    "/chat",
    response_model=AgentChatResponse,
    summary="调用受控 Agent 完成多步工具调用与知识库检索（非流式）",
)
async def create_agent_chat_completion(
    request: AgentChatRequest,
    runner: Annotated[AgentRunner, Depends(get_agent_runner)],
) -> AgentChatResponse:
    """执行完整 Agent 循环并返回聚合结果、引用来源与 Trace ID。"""
    result = await runner.run(
        messages=request.to_domain_messages(),
        options=request.to_domain_options(),
        max_steps_override=request.max_steps,
    )
    return AgentChatResponse.from_domain(result)


@router.post(
    "/chat/stream",
    summary="通过 SSE 实时流式推送 Agent 推理步骤、工具调用与最终回答",
    response_class=StreamingResponse,
)
async def stream_agent_chat_completion(
    request: AgentChatRequest,
    runner: Annotated[AgentRunner, Depends(get_agent_runner)],
) -> StreamingResponse:
    """以 Server-Sent Events 推送每一步 Agent 事件。"""
    domain_messages = request.to_domain_messages()
    domain_options = request.to_domain_options()

    async def event_stream() -> AsyncIterator[str]:
        async for event in runner.stream_run(
            messages=domain_messages,
            options=domain_options,
            max_steps_override=request.max_steps,
        ):
            payload = json.dumps(event.to_payload(), ensure_ascii=False)
            yield f"event: {event.event_type}\ndata: {payload}\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
