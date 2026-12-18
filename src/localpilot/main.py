"""LocalPilot 的 FastAPI 应用装配模块。"""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from localpilot.agent.runner import AgentRunner
from localpilot.agent.trace import TraceLogger
from localpilot.api.exception_handlers import register_exception_handlers
from localpilot.api.routes import web
from localpilot.api.routes.agent import router as agent_router
from localpilot.api.routes.chat import router as chat_router
from localpilot.api.routes.health import router as health_router
from localpilot.core.config import AgentSettings, FileToolSettings, LLMSettings
from localpilot.llm.openai_compatible import OpenAICompatibleLLMClient
from localpilot.services.chat import ChatService
from localpilot.tools.executor import ToolExecutor
from localpilot.tools.filesystem.paths import SafePathResolver
from localpilot.tools.filesystem.read import ReadTextFileTool
from localpilot.tools.filesystem.search import SearchFilesTool
from localpilot.tools.rag.indexer import LocalBM25Index
from localpilot.tools.rag.search import SearchKnowledgeBaseTool
from localpilot.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


def _build_tool_registry(file_settings: FileToolSettings) -> ToolRegistry:
    """根据显式配置的授权根目录装配受控工具白名单（默认拒绝）。"""
    registry = ToolRegistry()

    if file_settings.root_path is not None:
        try:
            workspace_resolver = SafePathResolver(file_settings.root_path)
        except ValueError:
            logger.warning("LOCALPILOT_FILE_ROOT_PATH 无效，文件工具未启用")
        else:
            registry.register(SearchFilesTool(workspace_resolver))
            registry.register(ReadTextFileTool(workspace_resolver))

    kb_root = file_settings.effective_kb_path
    if kb_root is not None:
        try:
            kb_resolver = SafePathResolver(kb_root)
        except ValueError:
            logger.warning("知识库目录无效，知识库检索工具未启用")
        else:
            registry.register(SearchKnowledgeBaseTool(LocalBM25Index(kb_resolver)))

    return registry


@asynccontextmanager
async def lifespan(application: FastAPI) -> AsyncIterator[None]:
    """管理与整个应用同生命周期的模型客户端、聊天服务和 Agent 服务。"""
    llm_settings = LLMSettings()
    file_settings = FileToolSettings()
    agent_settings = AgentSettings()

    llm_client = OpenAICompatibleLLMClient(llm_settings)
    registry = _build_tool_registry(file_settings)
    executor = ToolExecutor(
        registry,
        tool_timeout_seconds=agent_settings.tool_timeout_seconds,
        max_output_chars=agent_settings.max_tool_output_chars,
    )
    trace_logger = TraceLogger(agent_settings.trace_log_path)

    # 一个 AsyncClient 对应一个可复用连接池。把服务放进 app.state，
    # 可确保所有请求共享该连接池，同时仍能通过 FastAPI 依赖系统取得服务。
    application.state.chat_service = ChatService(llm_client)
    application.state.agent_runner = AgentRunner(
        llm_client=llm_client,
        registry=registry,
        executor=executor,
        settings=agent_settings,
        trace_logger=trace_logger,
        default_model=llm_settings.model,
    )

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
    application.include_router(agent_router)
    application.include_router(web.router)
    application.mount(
        "/assets",
        StaticFiles(directory=web.WEB_ASSETS_DIRECTORY),
        name="web-assets",
    )
    return application


app = create_app()
