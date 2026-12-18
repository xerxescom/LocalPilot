# LocalPilot Agent Architecture

LocalPilot uses a native Tool Calling state machine (`AgentRunner`) rather than heavy orchestration frameworks.

## Core Components
- `AgentRunner`: Executes bounded multi-step loops (`max_steps=5`, `total_timeout_seconds=120`).
- `ToolRegistry`: Explicit allowlist of registered read-only tools.
- `ToolExecutor`: Validates arguments via strict Pydantic schemas, enforces per-tool timeouts, and turns crashes into structured `ToolResult` errors for LLM self-recovery.
- `TraceLogger`: Emits sanitized single-line JSON traces without leaking host paths or secrets.
