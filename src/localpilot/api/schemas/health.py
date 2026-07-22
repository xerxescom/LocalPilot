"""应用健康检查的数据模型。"""

from typing import Literal

from pydantic import BaseModel


class HealthResponse(BaseModel):
    """健康检查接口的稳定响应契约。"""

    status: Literal["ok"] = "ok"
