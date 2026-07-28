"""非流式聊天接口。"""

from typing import Annotated

from fastapi import APIRouter, Body, Depends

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
    # openapi_examples 只影响接口文档，不会成为运行时默认参数。
    # 两组示例有意区分“省略后端可选项”和“调用方主动覆盖”。
    request: Annotated[
        ChatRequest,
        Body(
            openapi_examples={
                "server_defaults": {
                    "summary": "使用服务端默认值",
                    "description": (
                        "只提交消息。模型来自服务端配置，其他生成参数"
                        "交给模型服务决定。"
                    ),
                    "value": {
                        "messages": [
                            {
                                "role": "user",
                                "content": "请用一句话介绍 LocalPilot。",
                            }
                        ]
                    },
                },
                "override_generation_options": {
                    "summary": "覆盖模型与生成参数",
                    "description": "为当前请求显式指定模型、采样温度和输出上限。",
                    "value": {
                        "messages": [
                            {
                                "role": "system",
                                "content": "你是 LocalPilot 本地桌面助手。",
                            },
                            {
                                "role": "user",
                                "content": "请介绍你自己。",
                            },
                        ],
                        "model": "qwen3:14b",
                        "temperature": 0.7,
                        "max_tokens": 1024,
                    },
                },
            }
        ),
    ],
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
