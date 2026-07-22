"""应用配置模型。"""

from pydantic import AnyHttpUrl, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class LLMSettings(BaseSettings):
    """从环境变量或 `.env` 文件读取模型服务配置。"""

    model_config = SettingsConfigDict(
        env_prefix="LOCALPILOT_LLM_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    base_url: AnyHttpUrl = AnyHttpUrl("http://127.0.0.1:11434/v1")
    api_key: SecretStr = SecretStr("ollama")
    model: str = "qwen3:14b"
    timeout_seconds: float = Field(default=120.0, gt=0)

    @field_validator("model")
    @classmethod
    def validate_model(cls, value: str) -> str:
        """清理模型名称，并拒绝只有空白字符的配置。"""
        model = value.strip()
        if not model:
            raise ValueError("模型名称不能为空")
        return model
