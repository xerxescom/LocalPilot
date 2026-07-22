"""把应用异常转换为稳定的 HTTP 错误契约。"""

import logging
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from localpilot.core.exceptions import (
    LLMConnectionError,
    LLMError,
    LLMInvalidResponseError,
    LLMTimeoutError,
    LLMUpstreamError,
)

logger = logging.getLogger(__name__)


async def handle_llm_error(_: Request, exc: Exception) -> JSONResponse:
    """将模型层异常映射为客户端可理解且不泄露上游细节的响应。"""
    if not isinstance(exc, LLMError):
        # FastAPI 只会把注册的 LLMError 及其子类交给这里。该检查既保护
        # 类型边界，也避免未来错误注册后把未知异常伪装成模型故障。
        raise exc

    # 日志只记录异常类型，不记录提示词、API Key 或上游响应正文。
    logger.warning("模型调用失败：error_type=%s", type(exc).__name__)

    if isinstance(exc, LLMTimeoutError):
        status_code = HTTPStatus.GATEWAY_TIMEOUT
        detail = "模型生成超时"
    elif isinstance(exc, LLMConnectionError):
        status_code = HTTPStatus.SERVICE_UNAVAILABLE
        detail = "模型服务不可用"
    elif isinstance(exc, (LLMUpstreamError, LLMInvalidResponseError)):
        status_code = HTTPStatus.BAD_GATEWAY
        detail = "模型服务返回异常"
    else:
        status_code = HTTPStatus.BAD_GATEWAY
        detail = "模型调用失败"

    return JSONResponse(status_code=status_code, content={"detail": detail})


def register_exception_handlers(application: FastAPI) -> None:
    """为应用统一注册模型异常处理器。"""
    application.add_exception_handler(LLMError, handle_llm_error)
