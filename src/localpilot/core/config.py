"""应用配置模型。"""

from pathlib import Path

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


class FileToolSettings(BaseSettings):
    """文件工具与本地知识库的授权根目录配置。"""

    model_config = SettingsConfigDict(
        env_prefix="LOCALPILOT_FILE_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    root_path: Path | None = None
    kb_path: Path | None = None

    @property
    def effective_kb_path(self) -> Path | None:
        """未单独配置知识库路径时，复用授权文件根目录。"""
        return self.kb_path if self.kb_path is not None else self.root_path


class AgentSettings(BaseSettings):
    """Agent 状态机执行护栏与 Trace 配置。"""

    model_config = SettingsConfigDict(
        env_prefix="LOCALPILOT_AGENT_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    max_steps: int = Field(default=5, ge=1, le=20)
    total_timeout_seconds: float = Field(default=120.0, gt=0)
    tool_timeout_seconds: float = Field(default=15.0, gt=0)
    max_tool_calls_per_step: int = Field(default=3, ge=1, le=10)
    max_consecutive_tool_errors: int = Field(default=3, ge=1, le=10)
    max_tool_output_chars: int = Field(default=20_000, ge=500)
    max_turn_output_chars: int = Field(default=40_000, ge=1_000)
    trace_log_path: Path | None = None
