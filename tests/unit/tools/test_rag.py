"""本地 BM25 RAG 分块、中英双语检索与引用来源测试。"""

import asyncio
from pathlib import Path

from localpilot.tools.filesystem.paths import SafePathResolver
from localpilot.tools.rag.indexer import (
    LocalBM25Index,
    chunk_markdown_or_text,
    tokenize,
)
from localpilot.tools.rag.search import (
    SearchKnowledgeBaseArguments,
    SearchKnowledgeBaseTool,
)


def test_tokenize_supports_english_and_chinese() -> None:
    """分词器应同时提取英文词元与中文双字切词。"""
    tokens = tokenize("LocalPilot 安全沙箱路径校验")
    assert "localpilot" in tokens
    assert "安全" in tokens
    assert "沙箱" in tokens
    assert "路径" in tokens


def test_chunking_preserves_exact_line_numbers() -> None:
    """分块应保留准确的 1-based 起止行号，方便可验证引用。"""
    doc = (
        "# 架构说明\n"
        "第一段描述核心组件。\n"
        "包含 SafePathResolver 与 ToolExecutor。\n\n"
        "# 部署方式\n"
        "使用 Docker 只读挂载。\n"
    )
    chunks = chunk_markdown_or_text("arch.md", doc, max_chars=45, overlap_chars=15)

    assert len(chunks) >= 2
    assert chunks[0].source == "arch.md"
    assert chunks[0].start_line == 1
    assert chunks[-1].end_line == 6
    assert any("Docker" in chunk.text for chunk in chunks)


def test_search_knowledge_base_returns_citations_and_refreshes_on_edit(
    tmp_path: Path,
) -> None:
    """BM25 检索应返回准确 citation，并在文件变更后自动重建索引。"""
    (tmp_path / "deploy.md").write_text(
        "# Docker 部署\n"
        "容器以非 root 用户运行，根文件系统为只读模式。\n"
        "通过 host.docker.internal 访问宿主机 Ollama。\n",
        encoding="utf-8",
    )
    (tmp_path / "security.md").write_text(
        "# 安全策略\n"
        "所有路径经过 SafePathResolver 校验，拒绝符号链接。\n",
        encoding="utf-8",
    )

    index = LocalBM25Index(SafePathResolver(tmp_path))
    tool = SearchKnowledgeBaseTool(index)

    res1 = asyncio.run(
        tool.execute(
            call_id="rag-1",
            arguments=SearchKnowledgeBaseArguments(
                query="Docker 非 root 只读",
                top_k=2,
            ),
        )
    )
    assert res1.ok is True
    assert res1.data is not None
    results = res1.data["results"]
    assert isinstance(results, list)
    assert len(results) >= 1
    first = results[0]
    assert isinstance(first, dict)
    assert first["citation_id"] == "[1]"
    assert first["source"] == "deploy.md"
    assert first["start_line"] == 1

    # 新增文档后，指纹变化应自动触发索引更新。
    (tmp_path / "eval_notes.txt").write_text(
        "离线评测脚本位于 scripts/run_eval.py，支持 offline 与 live 双模式。\n",
        encoding="utf-8",
    )
    res2 = asyncio.run(
        tool.execute(
            call_id="rag-2",
            arguments=SearchKnowledgeBaseArguments(query="run_eval offline", top_k=2),
        )
    )
    assert res2.ok is True
    assert res2.data is not None
    results2 = res2.data["results"]
    assert isinstance(results2, list)
    assert any(
        isinstance(item, dict) and item.get("source") == "eval_notes.txt"
        for item in results2
    )
