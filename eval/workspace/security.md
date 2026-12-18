# LocalPilot Security & Sandbox Policy

## Path Isolation
All file and knowledge base tools pass through `SafePathResolver`.
- Only logical relative paths separated by `/` are permitted.
- Path traversal (`..`), Windows drive letters (`C:`), UNC paths (`//`), NUL bytes, hidden files (`.env`, `.git`), symlinks, and Windows junctions are strictly rejected.
- Error messages returned to the model never reveal host absolute paths.

## RAG Citations
`search_knowledge_base` uses a pure-Python bilingual Okapi BM25 index over `.md` and `.txt` files and returns `citation_id`, `source`, `start_line`, and `end_line` for verifiable grounding.
