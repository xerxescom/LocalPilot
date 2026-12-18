"""纯 Python 文档分块与中英双语 Okapi BM25 索引器。"""

import math
import re
from collections import Counter, deque
from dataclasses import dataclass
from pathlib import Path

from localpilot.tools.filesystem.paths import SafePathResolver

_SUPPORTED_SUFFIXES = {".md", ".txt"}
_MAX_KB_FILE_BYTES = 1_048_576
_ASCII_TOKEN_RE = re.compile(r"[a-z0-9_]+")
_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")

type _FileFingerprint = tuple[tuple[str, int, int], ...]


@dataclass(frozen=True, slots=True)
class DocumentChunk:
    """保留逻辑路径与精确起止行号的文档片段。"""

    source: str
    start_line: int
    end_line: int
    text: str


@dataclass(frozen=True, slots=True)
class SearchHit:
    """一次 BM25 检索命中结果。"""

    chunk: DocumentChunk
    score: float


def tokenize(text: str) -> list[str]:
    """中英双语分词：英文小写词元 + CJK 单字与二元词组。"""
    lowered = text.lower()
    tokens: list[str] = _ASCII_TOKEN_RE.findall(lowered)
    for run in _CJK_RUN_RE.findall(lowered):
        tokens.extend(run)
        if len(run) >= 2:
            tokens.extend(run[idx : idx + 2] for idx in range(len(run) - 1))
    return tokens


def chunk_markdown_or_text(
    source: str,
    content: str,
    *,
    max_chars: int = 500,
    overlap_chars: int = 80,
) -> list[DocumentChunk]:
    """按标题与长度切分文本，保留精确的 1-based 行号区间。"""
    lines = content.splitlines()
    if not lines:
        return []

    chunks: list[DocumentChunk] = []
    total_lines = len(lines)
    start_idx = 0

    while start_idx < total_lines:
        while start_idx < total_lines and not lines[start_idx].strip():
            start_idx += 1
        if start_idx >= total_lines:
            break

        end_idx = start_idx
        char_count = 0

        while end_idx < total_lines:
            line = lines[end_idx]
            is_heading = line.lstrip().startswith("#")
            if is_heading and end_idx > start_idx and char_count >= 120:
                break

            addition = len(line) + (1 if end_idx > start_idx else 0)
            if end_idx > start_idx and char_count + addition > max_chars:
                break

            char_count += addition
            end_idx += 1

        chunk_end_idx = end_idx - 1
        chunk_text = "\n".join(lines[start_idx : chunk_end_idx + 1]).strip()
        if chunk_text:
            chunks.append(
                DocumentChunk(
                    source=source,
                    start_line=start_idx + 1,
                    end_line=chunk_end_idx + 1,
                    text=chunk_text,
                )
            )

        if end_idx >= total_lines:
            break

        # 若下一个片段紧接着新标题，不向前重叠上一个章节末尾，保持引用边界干净。
        if lines[end_idx].lstrip().startswith("#"):
            start_idx = end_idx
            continue

        overlap_acc = 0
        next_start = end_idx
        while next_start - 1 > start_idx:
            candidate_len = len(lines[next_start - 1]) + 1
            if overlap_acc + candidate_len > overlap_chars:
                break
            overlap_acc += candidate_len
            next_start -= 1

        start_idx = next_start if next_start > start_idx else end_idx

    return chunks


class LocalBM25Index:
    """基于文件指纹自动失效重建的本地 Okapi BM25 索引。"""

    def __init__(
        self,
        resolver: SafePathResolver,
        *,
        k1: float = 1.5,
        b: float = 0.75,
    ) -> None:
        self._resolver = resolver
        self._k1 = k1
        self._b = b
        self._fingerprint: _FileFingerprint = ()
        self._chunks: tuple[DocumentChunk, ...] = ()
        self._doc_term_freqs: tuple[Counter[str], ...] = ()
        self._doc_lengths: tuple[int, ...] = ()
        self._idf: dict[str, float] = {}
        self._avg_doc_len: float = 0.0

    def search(self, query: str, *, top_k: int = 3) -> tuple[list[SearchHit], int]:
        """按 BM25 相关性检索最匹配的片段，并返回总片段数。"""
        self._ensure_fresh()
        total_chunks = len(self._chunks)
        if total_chunks == 0:
            return [], 0

        query_tokens = tokenize(query)
        if not query_tokens:
            return [], total_chunks

        unique_query_tokens = tuple(dict.fromkeys(query_tokens))
        scored: list[SearchHit] = []
        avg_len = self._avg_doc_len if self._avg_doc_len > 0 else 1.0

        for chunk, term_freqs, doc_len in zip(
            self._chunks,
            self._doc_term_freqs,
            self._doc_lengths,
            strict=True,
        ):
            if doc_len == 0:
                continue
            score = 0.0
            for token in unique_query_tokens:
                freq = term_freqs.get(token, 0)
                if freq == 0:
                    continue
                idf = self._idf.get(token, 0.0)
                numerator = freq * (self._k1 + 1.0)
                denominator = freq + self._k1 * (
                    1.0 - self._b + self._b * (doc_len / avg_len)
                )
                score += idf * (numerator / denominator)

            if score > 0.0:
                scored.append(SearchHit(chunk=chunk, score=score))

        scored.sort(
            key=lambda hit: (
                -hit.score,
                hit.chunk.source,
                hit.chunk.start_line,
            )
        )
        return scored[:top_k], total_chunks

    def _ensure_fresh(self) -> None:
        """检查文件列表与 mtime 指纹，变化时重建索引。"""
        files = self._discover_files()
        fingerprint = tuple((logical, mtime, size) for _, logical, mtime, size in files)
        if fingerprint == self._fingerprint:
            return

        chunks: list[DocumentChunk] = []
        for file_path, logical_path, _, _ in files:
            try:
                raw_bytes = file_path.read_bytes()
            except OSError:
                continue
            if b"\x00" in raw_bytes:
                continue
            try:
                content = raw_bytes.decode("utf-8-sig")
            except UnicodeDecodeError:
                continue
            chunks.extend(chunk_markdown_or_text(logical_path, content))

        term_freqs = tuple(Counter(tokenize(chunk.text)) for chunk in chunks)
        doc_lengths = tuple(sum(counter.values()) for counter in term_freqs)
        total_docs = len(chunks)
        avg_len = (sum(doc_lengths) / total_docs) if total_docs > 0 else 0.0

        doc_freq: Counter[str] = Counter()
        for counter in term_freqs:
            doc_freq.update(counter.keys())

        idf: dict[str, float] = {}
        for token, df in doc_freq.items():
            # Robertson-Sparck Jones 平滑 IDF，小语料库下也保证非负。
            idf[token] = math.log(1.0 + (total_docs - df + 0.5) / (df + 0.5))

        self._fingerprint = fingerprint
        self._chunks = tuple(chunks)
        self._doc_term_freqs = term_freqs
        self._doc_lengths = doc_lengths
        self._idf = idf
        self._avg_doc_len = avg_len

    def _discover_files(self) -> list[tuple[Path, str, int, int]]:
        """在安全边界内发现受支持的可索引文本文件。"""
        root = self._resolver.root_path
        queue = deque([root])
        discovered: list[tuple[Path, str, int, int]] = []

        while queue:
            current_dir = queue.popleft()
            try:
                children = sorted(
                    current_dir.iterdir(),
                    key=lambda item: item.name.lower(),
                )
            except OSError:
                continue

            for child in children:
                if not self._resolver.is_safe_entry(child):
                    continue
                if child.is_dir():
                    queue.append(child)
                    continue
                if not child.is_file():
                    continue
                if child.suffix.lower() not in _SUPPORTED_SUFFIXES:
                    continue
                try:
                    file_stat = child.stat()
                except OSError:
                    continue
                if file_stat.st_size > _MAX_KB_FILE_BYTES:
                    continue
                logical_path = child.relative_to(root).as_posix()
                discovered.append(
                    (
                        child,
                        logical_path,
                        file_stat.st_mtime_ns,
                        file_stat.st_size,
                    )
                )

        discovered.sort(key=lambda item: item[1])
        return discovered
