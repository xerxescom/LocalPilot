"""Application health endpoint."""

from fastapi import APIRouter

from localpilot.api.schemas.health import HealthResponse

router = APIRouter(tags=["health"])


@router.get(
    "/health",
    response_model=HealthResponse,
    summary="Check application health",
)
async def get_health() -> HealthResponse:
    """Report whether the LocalPilot API process is running."""
    return HealthResponse()
