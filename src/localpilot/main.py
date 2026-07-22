"""LocalPilot 的 FastAPI 应用装配模块。"""

from fastapi import FastAPI

from localpilot.api.routes.health import router as health_router


def create_app() -> FastAPI:
    """创建并配置独立的 LocalPilot 应用实例。"""
    application = FastAPI(
        title="LocalPilot API",
        description="本地优先的 AI 桌面助手后端",
        version="0.1.0",
    )
    application.include_router(health_router)
    return application


app = create_app()
