"""API contract tests for the health endpoint."""

from http import HTTPStatus

from fastapi.testclient import TestClient

from localpilot.main import create_app


def test_health_returns_ok() -> None:
    """A running application should expose a stable health response."""
    with TestClient(create_app()) as client:
        response = client.get("/health")

    assert response.status_code == HTTPStatus.OK
    assert response.json() == {"status": "ok"}
