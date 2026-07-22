"""应用内部使用的异常类型。"""


class LLMError(Exception):
    """所有模型调用异常的基类。"""


class LLMConnectionError(LLMError):
    """无法连接模型服务。"""


class LLMTimeoutError(LLMError):
    """模型服务未在配置时间内返回结果。"""


class LLMUpstreamError(LLMError):
    """模型服务返回了非成功 HTTP 状态码。"""

    def __init__(self, status_code: int) -> None:
        """记录上游状态码，但不暴露可能包含敏感信息的响应正文。"""
        self.status_code = status_code
        super().__init__(f"模型服务返回异常状态码：{status_code}")


class LLMInvalidResponseError(LLMError):
    """模型服务响应不符合当前支持的协议。"""
