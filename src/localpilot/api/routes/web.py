"""LocalPilot Web 界面入口。"""

from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse

# 静态页面放在 Python 包内部，而不是依赖启动命令的当前工作目录。
# 这样未来安装 Wheel 或构建 Docker 镜像时，资源定位方式仍然一致。
WEB_DIRECTORY = Path(__file__).resolve().parents[2] / "web"
WEB_ASSETS_DIRECTORY = WEB_DIRECTORY / "assets"

router = APIRouter()


@router.get("/", include_in_schema=False, response_class=FileResponse)
async def get_web_app() -> FileResponse:
    """返回 LocalPilot 单页聊天界面。"""
    return FileResponse(
        WEB_DIRECTORY / "index.html",
        media_type="text/html",
    )
