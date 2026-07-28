"""Web 聊天界面的静态资源契约测试。"""

from http import HTTPStatus

from fastapi.testclient import TestClient

from localpilot.main import create_app


def test_web_root_returns_chat_page() -> None:
    """根路径应返回包含关键交互控件的 LocalPilot 页面。"""
    with TestClient(create_app()) as client:
        response = client.get("/")

    assert response.status_code == HTTPStatus.OK
    assert response.headers["content-type"].startswith("text/html")
    assert "<title>LocalPilot</title>" in response.text
    assert 'id="chat-form"' in response.text
    assert 'id="message-input"' in response.text
    assert 'href="/docs"' in response.text


def test_web_assets_are_served_from_same_origin() -> None:
    """浏览器脚本和样式应由 FastAPI 同源提供。"""
    with TestClient(create_app()) as client:
        script_response = client.get("/assets/app.js")
        style_response = client.get("/assets/styles.css")

    assert script_response.status_code == HTTPStatus.OK
    assert "javascript" in script_response.headers["content-type"]
    assert 'fetch("/chat"' in script_response.text
    assert "textContent" in script_response.text

    assert style_response.status_code == HTTPStatus.OK
    assert style_response.headers["content-type"].startswith("text/css")
    assert ".app-shell" in style_response.text
    assert "@media (max-width: 760px)" in style_response.text


def test_web_page_is_not_listed_as_api_operation() -> None:
    """页面入口不属于公共 API 契约，不应出现在 Swagger 中。"""
    schema = create_app().openapi()

    assert "/" not in schema["paths"]
