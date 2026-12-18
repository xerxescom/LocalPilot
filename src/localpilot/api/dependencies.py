"""FastAPI 请求依赖。"""

from fastapi import Request

from localpilot.agent.runner import AgentRunner
from localpilot.services.chat import ChatService


def get_chat_service(request: Request) -> ChatService:
    """取得应用启动时创建的聊天服务。

    服务保存在 `app.state`，是因为它的生命周期与 FastAPI 应用一致，
    而不是与某一次 HTTP 请求一致。这里保持函数很小，也方便 API 测试
    通过 `dependency_overrides` 替换真实模型客户端。
    """
    service = getattr(request.app.state, "chat_service", None)
    if not isinstance(service, ChatService):
        # 正常请求只能发生在 lifespan 启动完成之后；触发此错误通常说明
        # 应用装配遗漏，而不是用户输入有问题，因此使用 RuntimeError。
        raise RuntimeError("聊天服务尚未完成初始化")
    return service


def get_agent_runner(request: Request) -> AgentRunner:
    """取得应用启动时创建的 AgentRunner 实例。"""
    runner = getattr(request.app.state, "agent_runner", None)
    if not isinstance(runner, AgentRunner):
        raise RuntimeError("Agent 服务尚未完成初始化")
    return runner
