"""带引用来源返回的本地知识库检索工具。"""

import asyncio

from pydantic import Field

from localpilot.tools.models import (
    JsonObject,
    JsonValue,
    ToolArguments,
    ToolDefinition,
    ToolErrorCode,
    ToolResult,
    ToolRisk,
)
from localpilot.tools.rag.indexer import LocalBM25Index


class SearchKnowledgeBaseArguments(ToolArguments):
    """`search_knowledge_base` 工具的严格输入参数。"""

    query: str = Field(
        min_length=1,
        max_length=256,
        description="要在本地知识库中检索的问题或关键词。",
    )
    top_k: int = Field(
        default=3,
        ge=1,
        le=10,
        description="返回的最相关片段数量（1 到 10）。",
    )


class SearchKnowledgeBaseTool:
    """轻量本地知识库 RAG 检索工具，返回带行号和引用编号的证据片段。"""

    def __init__(self, index: LocalBM25Index) -> None:
        self._index = index
        self._definition = ToolDefinition(
            name="search_knowledge_base",
            description=(
                "检索本地 Markdown/TXT 知识库，返回最相关的文本片段及引用来源"
                "（citation_id、source 逻辑路径、起止行号）。"
            ),
            risk=ToolRisk.READ_ONLY,
            arguments_model=SearchKnowledgeBaseArguments,
        )

    @property
    def definition(self) -> ToolDefinition:
        """返回工具元数据与 JSON Schema。"""
        return self._definition

    async def execute(
        self,
        *,
        call_id: str,
        arguments: ToolArguments,
    ) -> ToolResult:
        """校验查询参数并在工作线程中执行 BM25 检索。"""
        if not isinstance(arguments, SearchKnowledgeBaseArguments):
            return ToolResult.failed(
                call_id=call_id,
                tool_name=self.definition.name,
                code=ToolErrorCode.INVALID_ARGUMENTS,
                message="工具参数类型不匹配",
            )

        query = arguments.query.strip()
        if not query:
            return ToolResult.failed(
                call_id=call_id,
                tool_name=self.definition.name,
                code=ToolErrorCode.INVALID_ARGUMENTS,
                message="检索问题不能为空",
            )

        hits, total_chunks = await asyncio.to_thread(
            self._index.search,
            query,
            top_k=arguments.top_k,
        )

        serialized_hits: list[JsonValue] = [
            {
                "citation_id": f"[{idx}]",
                "source": hit.chunk.source,
                "start_line": hit.chunk.start_line,
                "end_line": hit.chunk.end_line,
                "score": round(hit.score, 4),
                "snippet": hit.chunk.text,
            }
            for idx, hit in enumerate(hits, start=1)
        ]

        data: JsonObject = {
            "query": query,
            "results": serialized_hits,
            "total_indexed_chunks": total_chunks,
        }
        return ToolResult.succeeded(
            call_id=call_id,
            tool_name=self.definition.name,
            data=data,
        )
