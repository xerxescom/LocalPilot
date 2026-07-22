"""FastAPI application assembly for LocalPilot."""

from fastapi import FastAPI

from localpilot.api.routes.health import router as health_router


def create_app() -> FastAPI:
    """Create and configure an isolated LocalPilot application instance."""
    application = FastAPI(
        title="LocalPilot API",
        description="Local-first AI desktop assistant backend",
        version="0.1.0",
    )
    application.include_router(health_router)
    return application


app = create_app()
