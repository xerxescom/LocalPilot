"""非流式聊天接口。"""

from typing import Annotated

from fastapi import APIRouter, Depends

from localpilot.api.dependencies import get_chat_service
from localpilot.api.schemas.chat import ChatRequest, ChatResponse
from localpilot.services.chat import ChatService

router = APIRouter(tags=["chat"])


@router.post(
    "/chat",
    response_model=ChatResponse,
    summary="调用本地模型完成一次非流式聊天",
    responses={
        502: {"description": "模型服务返回异常"},
        503: {"description": "模型服务不可用"},
        504: {"description": "模型生成超时"},
    },
)
async def create_chat_completion(
    request: ChatRequest,
    service: Annotated[ChatService, Depends(get_chat_service)],
) -> ChatResponse:
    """校验聊天请求，通过用例服务生成回复并转换为 API 响应。"""
    # 路由只描述正常用例流程。模型异常由全局处理器统一转换，避免每个
    # 将来的模型接口重复编写 try/except 和产生不一致的错误格式。
    result = await service.chat(
        messages=request.to_domain_messages(),
        options=request.to_domain_options(),
    )
    return ChatResponse.from_domain(result)
