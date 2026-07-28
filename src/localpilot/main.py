"""LocalPilot 的 FastAPI 应用装配模块。"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from localpilot.api.exception_handlers import register_exception_handlers
from localpilot.api.routes import web
from localpilot.api.routes.chat import router as chat_router
from localpilot.api.routes.health import router as health_router
from localpilot.core.config import LLMSettings
from localpilot.llm.openai_compatible import OpenAICompatibleLLMClient
from localpilot.services.chat import ChatService


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """管理与整个应用同生命周期的模型客户端和聊天服务。"""
    settings = LLMSettings()
    llm_client = OpenAICompatibleLLMClient(settings)

    # 一个 AsyncClient 对应一个可复用连接池。把 ChatService 放进 app.state，
    # 可确保所有请求共享该连接池，同时仍能通过 FastAPI 依赖系统取得服务。
    application.state.chat_service = ChatService(llm_client)

    try:
        yield
    finally:
        # 即使应用关闭过程中出现其他异常，也应释放客户端持有的连接资源。
        await llm_client.aclose()


def create_app() -> FastAPI:
    """创建并配置独立的 LocalPilot 应用实例。"""
    application = FastAPI(
        title="LocalPilot API",
        description="本地优先的 AI 桌面助手后端",
        version="0.1.0",
        lifespan=lifespan,
    )
    register_exception_handlers(application)
    application.include_router(health_router)
    application.include_router(chat_router)
    application.include_router(web.router)
    application.mount(
        "/assets",
        StaticFiles(directory=web.WEB_ASSETS_DIRECTORY),
        name="web-assets",
    )
    return application


app = create_app()
