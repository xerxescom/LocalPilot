"""模型服务配置测试。"""

import pytest
from pydantic import ValidationError
from pydantic_settings import SettingsConfigDict

from localpilot.core.config import LLMSettings


class _NoEnvLLMSettings(LLMSettings):
    """测试中关闭 `.env` 文件，避免受到开发者本地配置影响。"""

    model_config = SettingsConfigDict(
        env_prefix="LOCALPILOT_LLM_",
        env_file=None,
        extra="ignore",
    )


def test_llm_settings_have_ollama_defaults() -> None:
    """默认配置应能直接连接本机 Ollama。"""
    settings = _NoEnvLLMSettings()

    assert str(settings.base_url) == "http://127.0.0.1:11434/v1"
    assert settings.api_key.get_secret_value() == "ollama"
    assert settings.model == "qwen3:14b"
    assert settings.timeout_seconds == 120.0


def test_llm_settings_read_prefixed_environment_variables(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """环境变量应覆盖默认值，并清理模型名称两侧空白。"""
    monkeypatch.setenv("LOCALPILOT_LLM_BASE_URL", "http://localhost:1234/v1")
    monkeypatch.setenv("LOCALPILOT_LLM_API_KEY", "local-key")
    monkeypatch.setenv("LOCALPILOT_LLM_MODEL", "  local-model  ")
    monkeypatch.setenv("LOCALPILOT_LLM_TIMEOUT_SECONDS", "30")

    settings = _NoEnvLLMSettings()

    assert str(settings.base_url) == "http://localhost:1234/v1"
    assert settings.api_key.get_secret_value() == "local-key"
    assert settings.model == "local-model"
    assert settings.timeout_seconds == 30.0


def test_llm_settings_reject_blank_model() -> None:
    """空白模型名称应在应用启动阶段被拒绝。"""
    with pytest.raises(ValidationError, match="模型名称不能为空"):
        _NoEnvLLMSettings(model="   ")


def test_llm_settings_reject_non_positive_timeout() -> None:
    """非正数超时应在应用启动阶段被拒绝。"""
    with pytest.raises(ValidationError, match="greater than 0"):
        _NoEnvLLMSettings(timeout_seconds=0)
