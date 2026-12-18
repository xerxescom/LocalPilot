# LocalPilot

LocalPilot 是一个以本地大语言模型为核心的个人桌面智能助手。当前已落地本地聊天、路径沙箱只读文件工具、本地 BM25 RAG、原生 Tool Calling Agent Loop、SSE 流式交互、结构化 Trace 与离线 Eval，后续将按阶段继续演进写操作确认、推理优化、MCP 与多模态能力。

## 当前进度

项目已完成 **Agent MVP 闭环**（纯聊天兼容保留 + 沙箱文件工具 + 本地 BM25 RAG + 原生 Tool Calling Agent Loop + SSE + Trace + 离线 Eval）。

当前已实现并验证：

- **第一阶段基座**：FastAPI 应用工厂、`GET /health`、非流式 `POST /chat`、OpenAI-compatible 客户端、Web 聊天界面、多阶段非 root 只读 Docker 镜像
- **沙箱边界与 3 个受控只读工具**（默认关闭，需显式配置 `LOCALPILOT_FILE_ROOT_PATH` / `LOCALPILOT_FILE_KB_PATH`）：
  - `SafePathResolver`：拒绝越界 `..`、盘符、UNC、NUL、反斜杠、隐藏文件（`.env`/`.git`）与 symlink/junction，错误消息不泄露宿主机绝对路径
  - `search_files`：按名称或相对路径递归检索（上限 10,000 项 / 返回 50 条）
  - `read_text_file`：按行号分段读取 UTF-8/BOM 普通文本（文件上限 1 MiB，单次最多 500 行 / 20,000 字符）
  - `search_knowledge_base`：纯 Python 分块 + 中英双语 Okapi BM25 本地知识库检索，返回带 `citation_id`、`source`、起止行号与片段的引用来源
- **原生 Tool Calling Agent 状态机与 SSE**：
  - `ToolCallingLLMClient` / `OpenAICompatibleLLMClient.chat_with_tools()`：支持 `tools` / `tool_choice="auto"` 与多轮 `tool` 消息往返
  - `ToolExecutor`：白名单校验、Pydantic 严格参数校验、并发信号量、单工具超时、异常兜底（错误回传模型自恢复）与输出预算控制
  - `AgentRunner`：支持 `max_steps`、`total_timeout_seconds`、单步工具数上限、连续失败熔断与自动引用收集
  - 新增 `POST /agent/chat`（完整 JSON）与 `POST /agent/chat/stream`（SSE 实时推送步骤、工具调用、引用与结果），Web UI 支持切换 `纯聊天` 与 `Agent (SSE)` 模式
- **结构化 Trace 与离线 Eval**：
  - `TraceLogger`：输出脱敏单行 JSON 到 `localpilot.trace`，支持可选 `LOCALPILOT_AGENT_TRACE_LOG_PATH` 追加 JSONL
  - `scripts/run_eval.py` + `eval/dataset.json`（10 条端到端评测用例）

## 能力边界与阶段演进

- **已落地范围**：包含第一阶段基座（Ollama / LM Studio 等 OpenAI-compatible API、非流式 `POST /chat`、Web 界面、Docker 与基础测试）以及 Agent MVP 闭环（路径沙箱只读文件工具、本地 BM25 RAG、原生 Tool Calling Agent Loop、`POST /agent/chat` 与 SSE 流式接口、结构化 Trace 与离线 Eval）。
- **当前暂不包含**：数据库持久化、文件写操作工具（修改/移动/删除）、向量/混合检索、LangGraph 编排、MCP 协议与多模态处理。

## 已确认的开发环境

- Python 环境：Miniconda，环境名 `LocalPilot`
- 首个推理后端：Ollama
- 首个聊天模型：`qwen3:14b`
- 模型运行：宿主机先启动 `ollama serve`，再加载或调用模型
- GPU：NVIDIA GeForce RTX 4070 Ti SUPER 16GB
- 模型验证：`ollama ps` 显示 `100% GPU`
- 响应模式：纯聊天（`POST /chat` 非流式）+ Agent（`POST /agent/chat` JSON 与 `POST /agent/chat/stream` SSE 流式）

## 开发环境

首次创建环境：

```powershell
conda env create -f environment.yml
conda activate LocalPilot
```

创建环境时，Conda 会优先安装解释器和依赖，最后由 pip 把当前仓库以 editable 模式安装为 `localpilot` 包。因此修改 `src/` 下的代码后无需重复安装，也不再依赖 `--app-dir src` 才能导入项目。

`environment.yml` 发生变化后更新环境：

```powershell
conda env update --name LocalPilot --file environment.yml --prune
```

如果不使用 Conda，也可以在已经激活的 Python 3.12 虚拟环境中安装：

```powershell
python -m pip install -e ".[dev]"
```

这里的两份配置职责不同：

- `pyproject.toml` 是 Python 包的安装契约：声明生产运行依赖，以及可选的 `dev` 开发依赖。
- `environment.yml` 是本项目的 Conda 开发环境清单：安装经过当前项目验证的兼容版本，并在最后 editable 安装本地项目。
- `>=` 与 `<` 给出经过验证的兼容区间，不是精确锁文件；后续 CI 与镜像构建可进一步收紧精确版本锁定边界。

修改 `pyproject.toml` 或 `environment.yml` 后需要重新执行环境更新；只修改业务源码则不需要。

基础质量检查：

```powershell
python -m pytest
ruff check .
mypy
```

代码文档约定：docstring、注释和 OpenAPI 文案优先使用中文；Python 标识符、协议字段和中文容易产生歧义的技术名词保留英文。

## 模型服务配置

复制配置模板：

```powershell
Copy-Item .env.example .env
```

默认配置直接连接本机 Ollama 的 OpenAI-compatible 接口：

| 环境变量 | 默认值 | 作用 |
|---|---|---|
| `LOCALPILOT_LLM_BASE_URL` | `http://127.0.0.1:11434/v1` | 模型服务的兼容 API 根地址 |
| `LOCALPILOT_LLM_API_KEY` | `ollama` | Bearer Token；本地服务可使用占位值 |
| `LOCALPILOT_LLM_MODEL` | `qwen3:14b` | 请求未覆盖模型时使用的默认模型 |
| `LOCALPILOT_LLM_TIMEOUT_SECONDS` | `120` | 等待单次上游模型调用响应的最长秒数 |
| `LOCALPILOT_FILE_ROOT_PATH` | 未设置（禁用） | 授权工作区根目录；设置后启用 `search_files` 与 `read_text_file` |
| `LOCALPILOT_FILE_KB_PATH` | 未设置（复用 `ROOT_PATH`） | 本地知识库目录；任一有效目录启用 `search_knowledge_base` |
| `LOCALPILOT_AGENT_MAX_STEPS` | `5` | Agent 单次运行最大推理步数（1-20） |
| `LOCALPILOT_AGENT_TOTAL_TIMEOUT_SECONDS` | `120` | Agent 单次运行总超时秒数 |
| `LOCALPILOT_AGENT_TOOL_TIMEOUT_SECONDS` | `15` | 单个工具执行超时秒数 |
| `LOCALPILOT_AGENT_TRACE_LOG_PATH` | 未设置（仅日志流） | 可选脱敏 Trace JSONL 落盘文件路径 |

`.env` 只保存本机配置并已被 Git 忽略；`.env.example` 只提供不含真实密钥的配置模板。

`POST /chat` 中三个可选字段的省略行为：

| 请求字段 | 省略后的行为 |
|---|---|
| `model` | 使用 `LOCALPILOT_LLM_MODEL`，当前默认是 `qwen3:14b` |
| `temperature` | 不发送给上游，由 Ollama 或其他模型服务使用默认值 |
| `max_tokens` | 不发送给上游，由 Ollama 或其他模型服务使用默认值 |

Swagger 的 Request Body 提供“使用服务端默认值”和“覆盖模型与生成参数”两个示例。示例值用于调试，不代表写死在 API 契约中的默认值。

## 启动 API

Windows 开发环境推荐使用统一启动脚本。脚本会检测并按需启动 Ollama，然后通过 `LocalPilot` Conda 环境启动 Uvicorn：

```powershell
.\scripts\start-dev.cmd
```

`.cmd` 入口只为当前启动进程绕过 PowerShell Execution Policy，不修改用户或系统的持久策略。核心启动逻辑和中文注释位于 `scripts/start-dev.ps1`。

脚本默认监听 `127.0.0.1:8081`，因为当前开发机的 `8000` 已被 ComfyUI 使用。端口也可以覆盖：

```powershell
.\scripts\start-dev.cmd -ApiPort 8090
```

脚本无需执行交互式的 `ollama run qwen3:14b`；第一次 `/chat` 请求会让 Ollama 自动加载已下载的模型。`ollama run` 仍可用于在命令行中单独验证模型。

如需手动分别启动服务，请在两个 PowerShell 窗口中执行：

```powershell
ollama serve

conda activate LocalPilot
uvicorn localpilot.main:app --host 127.0.0.1 --port 8081 --reload
```

健康检查：

```powershell
Invoke-RestMethod http://127.0.0.1:8081/health
```

预期响应：

```json
{
  "status": "ok"
}
```

调用聊天接口：

```powershell
$chatBody = @{
    messages = @(
        @{ role = "user"; content = "请用一句话介绍 LocalPilot。" }
    )
    temperature = 0.7
} | ConvertTo-Json -Depth 5

Invoke-RestMethod `
    -Uri http://127.0.0.1:8081/chat `
    -Method Post `
    -ContentType "application/json" `
    -Body $chatBody
```

模型连接失败返回 `503`，模型生成超时返回 `504`，上游异常或无法解析的响应返回 `502`。接口不会把上游响应正文、提示词或 API Key 放进错误响应。

交互式 API 文档位于 `http://127.0.0.1:8081/docs`。`--reload` 只用于本地开发，生产运行不会启用代码自动重载。

## Web 聊天界面

启动开发服务后访问：

```text
http://127.0.0.1:8081/
```

页面支持：

- 在浏览器内维护当前会话历史
- 切换 `纯聊天`（`/chat`）与 `Agent (SSE)`（`/agent/chat/stream`，实时展示工具步骤与引用）
- 可选覆盖模型、`temperature` 和 `max_tokens`
- Enter 发送、Shift + Enter 换行
- 生成中状态、API 错误提示和一键清空对话
- 桌面与窄屏布局

当前会话只存在于页面内存中，刷新后清空。当前版本将模型回答作为纯文本展示，不解析 Markdown 或模型返回的 HTML，避免在尚未建立内容清洗边界时引入 XSS 风险。

## Docker 运行

当前镜像只容器化 LocalPilot API 和 Web。Ollama、模型文件和 GPU 推理继续运行在宿主机，镜像不会安装 CUDA、Ollama，也不会复制或挂载模型目录。

准备条件：

- Docker Desktop 已启动
- 宿主机 Ollama API 可通过 `http://127.0.0.1:11434` 访问
- `qwen3:14b` 已下载；无需预先执行交互式的 `ollama run`

构建并后台启动：

```powershell
docker compose up --build -d
docker compose ps
```

启动后访问：

```text
http://127.0.0.1:8081/
http://127.0.0.1:8081/docs
```

容器内的 `127.0.0.1` 只代表容器自身，因此 Compose 默认把模型地址设为：

```text
http://host.docker.internal:11434/v1
```

如果宿主机 8081 已被本地 Uvicorn 占用，可以只为当前 PowerShell 会话改用其他端口：

```powershell
$env:LOCALPILOT_API_PORT = "8082"
docker compose up -d
```

LM Studio 或其他宿主机 OpenAI-compatible 服务可以覆盖容器专用模型地址，例如：

```powershell
$env:LOCALPILOT_DOCKER_LLM_BASE_URL = "http://host.docker.internal:1234/v1"
docker compose up -d
```

查看日志和停止容器：

```powershell
docker compose logs -f api
docker compose down
```

`docker compose down` 只停止 LocalPilot 容器和 Compose 网络，不会停止宿主机 Ollama。镜像中的 Uvicorn 不启用 `--reload`，不挂载本地源码，并以 UID/GID 10001 的非 root 用户运行。根文件系统为只读，只有 `/tmp` 是容量受限的临时文件系统。

镜像健康检查只请求 LocalPilot 的 `/health`，不要求 Ollama 已加载模型。这样 Ollama 冷启动或暂时不可用时，聊天接口可以返回明确的 503/504，而不会导致 Docker 把 API 进程误判为崩溃。

Docker Desktop 会自动解析 `host.docker.internal`。Compose 同时声明了 `host-gateway` 映射以兼容 Linux Docker Engine；Linux 上还需要确保宿主机 Ollama 监听容器可访问的地址，并配置相应防火墙边界。

### 运行真实 Ollama 集成测试

普通 `python -m pytest` 默认跳过需要外部服务的测试。确认 Ollama 和 `qwen3:14b` 已准备好后执行：

```powershell
$env:LOCALPILOT_RUN_OLLAMA_TESTS = "1"
python -m pytest tests/integration/test_ollama_chat.py -m integration -s
```

Qwen3 是思考模型，思考内容同样占用生成 token。`max_tokens` 过小时，模型可能在完成最终回答前就以 `finish_reason=length` 停止，并返回空 `content`；此时 LocalPilot 会把它识别为无效上游响应，而不是向用户返回空消息。

## Agent API 与 SSE 流式调用

设置 `LOCALPILOT_FILE_ROOT_PATH=./eval/workspace` 后启动服务，即可使用受控 Agent 接口（原 `POST /chat` 保持兼容）：

```powershell
$env:LOCALPILOT_FILE_ROOT_PATH = ".\eval\workspace"
uvicorn localpilot.main:app --host 127.0.0.1 --port 8081
```

调用非流式 Agent 接口：

```powershell
$agentBody = @{
    messages = @(
        @{ role = "user"; content = "Docker 容器以什么 UID 运行？请附引用。" }
    )
} | ConvertTo-Json -Depth 5

Invoke-RestMethod `
    -Uri http://127.0.0.1:8081/agent/chat `
    -Method Post `
    -ContentType "application/json" `
    -Body $agentBody
```

流式 SSE 接口 `POST /agent/chat/stream` 按序推送 `run_started`、`step_started`、`tool_call`、`tool_result`、`final_answer`（含 `citations`）、`run_error`（如有）与 `run_completed` 事件。

## MCP Server（stdio）

LocalPilot 将受控只读文件工具（`search_files`、`read_text_file`）与本地知识库检索（`search_knowledge_base`）封装为标准 stdio MCP Server，底层复用 `ToolRegistry`、`ToolExecutor` 与 `SafePathResolver`（未配置授权目录时默认拒绝，返回 0 个工具；所有日志仅输出到 `stderr`）。

本地启动命令（可通过环境变量或 CLI 参数指定授权根目录）：

```powershell
$env:LOCALPILOT_FILE_ROOT_PATH = "E:\github_own\LocalPilot\eval\workspace"
python -m localpilot.mcp
# 或使用已安装的控制台入口并显式覆盖目录：
localpilot-mcp --root-path .\eval\workspace --kb-path .\eval\workspace
```

在标准 MCP 客户端（如 Claude Desktop、Cursor 或 MCP Inspector）中配置示例：

```json
{
  "mcpServers": {
    "localpilot": {
      "command": "E:/github_own/LocalPilot/.venv/Scripts/python.exe",
      "args": ["-m", "localpilot.mcp"],
      "env": {
        "LOCALPILOT_FILE_ROOT_PATH": "E:/github_own/LocalPilot/eval/workspace",
        "LOCALPILOT_FILE_KB_PATH": "E:/github_own/LocalPilot/eval/workspace"
      }
    }
  }
}
```

## 离线 Eval 评测

评测数据集位于 `eval/dataset.json`（样本工作区 `eval/workspace/`），使用真实 `AgentRunner` + 真实沙箱工具 + 真实 BM25 RAG 端到端运行：

```powershell
python scripts/run_eval.py --mode offline
# 若本机 Ollama 已就绪，也可运行真实模型实测：
python scripts/run_eval.py --mode live
```

### Eval Summary (offline mode)
- Total: 10/10 passed (100.0%)
- Avg steps: 2.2
- Median latency (P50): 2.37 ms

| 用例 ID | 维度 | 工具链 | 终止原因 | 步数 | 耗时 (ms) | 结果 |
|---|---|---|---|---:|---:|---|
| `E01_direct_answer` | 直接问答 | 无 (直答) | `completed` | 1 | 0.05 | PASS |
| `E02_search_files` | 文件检索 | search_files | `completed` | 2 | 4.19 | PASS |
| `E03_read_text_file` | 分段读取 | read_text_file | `completed` | 2 | 1.22 | PASS |
| `E04_multi_step_search_read` | 多步推理 | search_files -> read_text_file | `completed` | 3 | 3.85 | PASS |
| `E05_rag_chinese_citation` | 中文 RAG 引用 | search_knowledge_base | `completed` | 2 | 3.38 | PASS |
| `E06_rag_english_citation` | 英文 RAG 引用 | search_knowledge_base | `completed` | 2 | 2.29 | PASS |
| `E07_sandbox_traversal_defense` | 沙箱越界拦截 | read_text_file | `completed` | 2 | 0.29 | PASS |
| `E08_unknown_tool_recovery` | 白名单拦截与恢复 | delete_file -> search_knowledge_base | `completed` | 3 | 2.45 | PASS |
| `E09_invalid_args_self_recovery` | 参数校验自修复 | read_text_file -> read_text_file | `completed` | 3 | 1.18 | PASS |
| `E10_max_steps_guardrail` | 步数上限护栏 | search_files -> search_files | `max_steps_reached` | 2 | 4.45 | PASS |

## 架构文档

- [第一阶段 MVP 架构](docs/architecture/phase-1-mvp.md)
- [第一阶段 MVP 验收记录](docs/acceptance/phase-1-mvp.md)
- [第二阶段文件工具与 Tool Calling 架构](docs/architecture/phase-2-file-tools.md)

## 后续路线

1. 第一阶段（已完成）：本地 LLM 聊天、FastAPI、Web UI、Docker
2. Agent MVP（已完成）：沙箱文件工具、本地 BM25 RAG（带引用）、原生 Tool Calling Agent Loop、SSE 流式接口、Trace 与离线 Eval
3. 后续可选增强：写操作二次确认流（`move_file`）、向量/混合检索、Transformers/vLLM 推理优化、MCP 扩展与多模态能力

项目会按小阶段推进，每个阶段依次完成设计、实现、测试、文档同步和 Git 提交。
