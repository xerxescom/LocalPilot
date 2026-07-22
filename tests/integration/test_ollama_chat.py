"""需要本机 Ollama 的完整聊天链路集成测试。"""

import os
from http import HTTPStatus

import pytest
from fastapi.testclient import TestClient

from localpilot.main import create_app

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        os.getenv("LOCALPILOT_RUN_OLLAMA_TESTS") != "1",
        reason="设置 LOCALPILOT_RUN_OLLAMA_TESTS=1 后才连接本机 Ollama",
    ),
]


def test_chat_with_local_ollama() -> None:
    """通过真实 FastAPI、适配器和 Ollama 生成一条非空回复。"""
    with TestClient(create_app()) as client:
        response = client.post(
            "/chat",
            json={
                "messages": [
                    {
                        "role": "user",
                        "content": "只回答 pong，不要添加其他内容。",
                    }
                ],
                "temperature": 0,
            },
        )

    assert response.status_code == HTTPStatus.OK
    body = response.json()
    assert body["message"]["role"] == "assistant"
    assert body["message"]["content"].strip()
    assert body["model"]
