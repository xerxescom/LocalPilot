"""应用健康检查接口。"""

from fastapi import APIRouter

from localpilot.api.schemas.health import HealthResponse

router = APIRouter(tags=["health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="检查应用健康状态",
)
async def get_health() -> HealthResponse:
    """报告 LocalPilot API 进程是否正常运行。"""
    return HealthResponse()
