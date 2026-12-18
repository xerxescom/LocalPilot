"""受控工具白名单的共享装配工厂。"""

import logging

from localpilot.core.config import FileToolSettings
from localpilot.tools.filesystem.paths import SafePathResolver
from localpilot.tools.filesystem.read import ReadTextFileTool
from localpilot.tools.filesystem.search import SearchFilesTool
from localpilot.tools.rag.indexer import LocalBM25Index
from localpilot.tools.rag.search import SearchKnowledgeBaseTool
from localpilot.tools.registry import ToolRegistry

logger = logging.getLogger(__name__)


def build_tool_registry(file_settings: FileToolSettings) -> ToolRegistry:
    """根据显式配置的授权根目录装配受控工具白名单（默认拒绝）。"""
    registry = ToolRegistry()

    if file_settings.root_path is not None:
        try:
            workspace_resolver = SafePathResolver(file_settings.root_path)
        except ValueError:
            logger.warning("LOCALPILOT_FILE_ROOT_PATH 无效，文件工具未启用")
        else:
            registry.register(SearchFilesTool(workspace_resolver))
            registry.register(ReadTextFileTool(workspace_resolver))

    kb_root = file_settings.effective_kb_path
    if kb_root is not None:
        try:
            kb_resolver = SafePathResolver(kb_root)
        except ValueError:
            logger.warning("知识库目录无效，知识库检索工具未启用")
        else:
            registry.register(SearchKnowledgeBaseTool(LocalBM25Index(kb_resolver)))

    return registry
