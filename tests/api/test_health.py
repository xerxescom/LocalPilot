"""健康检查接口的 API 契约测试。"""

from http import HTTPStatus

from fastapi.testclient import TestClient

from localpilot.main import create_app


def test_health_returns_ok() -> None:
    """正常运行的应用应返回稳定的健康状态。"""
    with TestClient(create_app()) as client:
        response = client.get("/health")

    assert response.status_code == HTTPStatus.OK
    assert response.json() == {"status": "ok"}
