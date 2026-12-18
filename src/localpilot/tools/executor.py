"""受控工具执行器：负责白名单、严格校验、超时、并发限流与异常兜底。"""

import asyncio
import json
import logging

from pydantic import ValidationError

from localpilot.tools.models import (
    ToolCall,
    ToolErrorCode,
    ToolResult,
)
from localpilot.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


def serialize_tool_result(result: ToolResult, *, max_chars: int = 20_000) -> str:
    """将 ToolResult 序列化为传回模型的紧凑 JSON，并应用字符预算上限。"""
    payload: dict[str, object]
    if result.ok:
        payload = {"ok": True, "data": dict(result.data or {})}
    else:
        assert result.error is not None
        payload = {
            "ok": False,
            "error": {
                "code": result.error.code.value,
                "message": result.error.message,
            },
        }

    rendered = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
    if len(rendered) <= max_chars:
        return rendered

    # 超出预算时返回合法且紧凑的截断提示 JSON，避免破坏工具消息协议。
    preview_budget = max(128, max_chars - 180)
    truncated_payload = {
        "ok": result.ok,
        "truncated": True,
        "max_chars": max_chars,
        "preview": rendered[:preview_budget],
    }
    return json.dumps(
        truncated_payload,
        ensure_ascii=False,
        separators=(",", ":"),
    )[:max_chars]


class ToolExecutor:
    """统一校验并安全执行 `ToolRegistry` 中注册的工具。"""

    def __init__(
        self,
        registry: ToolRegistry,
        *,
        tool_timeout_seconds: float = 15.0,
        max_concurrency: int = 4,
        max_output_chars: int = 20_000,
    ) -> None:
        if tool_timeout_seconds <= 0:
            raise ValueError("tool_timeout_seconds 必须大于 0")
        if max_concurrency <= 0:
            raise ValueError("max_concurrency 必须大于 0")
        if max_output_chars <= 0:
            raise ValueError("max_output_chars 必须大于 0")

        self._registry = registry
        self._tool_timeout_seconds = tool_timeout_seconds
        self._semaphore = asyncio.Semaphore(max_concurrency)
        self._max_output_chars = max_output_chars

    @property
    def max_output_chars(self) -> int:
        """返回单次工具输出允许的最大字符数。"""
        return self._max_output_chars

    async def execute(self, call: ToolCall) -> ToolResult:
        """校验调用并返回统一 ToolResult；工具故障不会抛出未捕获异常。"""
        if call.arguments_error is not None:
            return ToolResult.failed(
                call_id=call.call_id,
                tool_name=call.name,
                code=ToolErrorCode.INVALID_ARGUMENTS,
                message=call.arguments_error,
            )

        tool = self._registry.get(call.name)
        if tool is None:
            return ToolResult.failed(
                call_id=call.call_id,
                tool_name=call.name,
                code=ToolErrorCode.UNKNOWN_TOOL,
                message=f"未注册的工具：{call.name}",
            )

        try:
            validated_args = tool.definition.arguments_model.model_validate(
                dict(call.arguments)
            )
        except ValidationError as exc:
            error_fields = [
                ".".join(str(part) for part in err.get("loc", ()))
                for err in exc.errors()
            ]
            field_hint = ", ".join(part for part in error_fields if part)
            detail = (
                f"工具参数校验失败（字段：{field_hint}）"
                if field_hint
                else "工具参数校验失败"
            )
            return ToolResult.failed(
                call_id=call.call_id,
                tool_name=call.name,
                code=ToolErrorCode.INVALID_ARGUMENTS,
                message=detail,
            )

        try:
            async with self._semaphore:
                return await asyncio.wait_for(
                    tool.execute(
                        call_id=call.call_id,
                        arguments=validated_args,
                    ),
                    timeout=self._tool_timeout_seconds,
                )
        except TimeoutError:
            logger.warning("工具执行超时：tool_name=%s", call.name)
            return ToolResult.failed(
                call_id=call.call_id,
                tool_name=call.name,
                code=ToolErrorCode.TOOL_TIMEOUT,
                message="工具执行超时，请缩小查询范围或稍后重试",
            )
        except Exception as exc:
            logger.warning(
                "工具执行发生未预期异常：tool_name=%s error_type=%s",
                call.name,
                type(exc).__name__,
            )
            return ToolResult.failed(
                call_id=call.call_id,
                tool_name=call.name,
                code=ToolErrorCode.TOOL_EXECUTION_ERROR,
                message="工具执行发生内部错误",
            )
