# LocalPilot

LocalPilot 是一个以本地大语言模型为核心的个人桌面智能助手。项目将按照真实工程流程逐步实现本地聊天、文件工具、RAG 知识库、Agent、模型部署优化、MCP 和多模态能力。

## 当前进度

项目已完成 **第一阶段：MVP** 的工程闭环，当前进入 **第二阶段：文件工具与 Tool Calling** 的设计和实现。

当前已完成：

- 第一阶段需求边界
- MVP 架构设计
- 本地推理方案确认
- 主模型和运行方式确认
- Miniconda 环境声明
- Python 项目基础结构和开发工具配置
- FastAPI 应用工厂
- `GET /health` 健康检查和 API 测试
- 聊天领域模型、`LLMClient` 协议和 `ChatService`
- OpenAI-compatible 非流式模型适配器
- LLM 环境配置和上游异常边界
- 非流式 `POST /chat`、请求约束和错误状态映射
- FastAPI 生命周期中的模型客户端资源管理
- 可显式开启的真实 Ollama 集成测试
- FastAPI 同源托管的 Web 聊天界面
- 页面内消息历史、生成设置、加载状态和错误提示
- Python 运行依赖、开发依赖和 Wheel 元数据声明
- Conda 环境中的 LocalPilot editable 安装
- LocalPilot API/Web 多阶段 Docker 镜像
- 容器到宿主机 Ollama 的调用链路
- 非 root、只读文件系统和容器健康检查
- 第一阶段 MVP 验收记录和已知限制基线
- 第二阶段文件工具范围、Tool Calling 协议和威胁模型
- 严格工具参数基类，以及工具定义、调用、结果和错误码领域契约
- 只允许显式注册工具的 `ToolRegistry`
- 区分普通文本回答与 assistant 工具调用的 LLM 联合结果类型

下一步实现授权根目录配置和安全路径解析器；仍暂不执行具体文件工具。

## 第一阶段 MVP

第一阶段只实现以下能力：

- 通过 Ollama、LM Studio 或其他 OpenAI-compatible API 调用本地模型
- 提供非流式 `POST /chat` 接口
- 提供简单 Web 聊天页面
- 支持本地运行和 Docker 运行
- 建立配置、日志、异常处理和测试基础

本阶段不包含数据库、RAG、Tool Calling、Agent、LangGraph、MCP 和多模态处理。

## 已确认的开发环境

- Python 环境：Miniconda，环境名 `LocalPilot`
- 首个推理后端：Ollama
- 首个聊天模型：`qwen3:14b`
- 模型运行：宿主机先启动 `ollama serve`，再加载或调用模型
- GPU：NVIDIA GeForce RTX 4070 Ti SUPER 16GB
- 模型验证：`ollama ps` 显示 `100% GPU`
- 第一版响应模式：非流式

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
- `>=` 与 `<` 给出经过验证的兼容区间，不是精确锁文件；Docker 和 CI 阶段会继续收紧可复现边界。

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
| `LOCALPILOT_LLM_TIMEOUT_SECONDS` | `120` | 等待完整非流式响应的最长秒数 |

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
- 可选覆盖模型、`temperature` 和 `max_tokens`
- Enter 发送、Shift + Enter 换行
- 生成中状态、API 错误提示和一键清空对话
- 桌面与窄屏布局

当前会话只存在于页面内存中，刷新后清空。第一版将模型回答作为纯文本展示，不解析 Markdown 或模型返回的 HTML，避免在尚未建立内容清洗边界时引入 XSS 风险。

## Docker 运行

MVP 只容器化 LocalPilot API 和 Web。Ollama、模型文件和 GPU 推理继续运行在宿主机，镜像不会安装 CUDA、Ollama，也不会复制或挂载模型目录。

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

## 架构文档

- [第一阶段 MVP 架构](docs/architecture/phase-1-mvp.md)
- [第一阶段 MVP 验收记录](docs/acceptance/phase-1-mvp.md)
- [第二阶段文件工具与 Tool Calling 架构](docs/architecture/phase-2-file-tools.md)

## 后续路线

1. 第一阶段（已完成）：本地 LLM 聊天、FastAPI、Web UI、Docker
2. 第二阶段（进行中）：文件工具与 Tool Calling
3. 第三阶段：PDF、Markdown、TXT 本地知识库 RAG
4. 第四阶段：Agent Loop、Planner、Memory、LangGraph
5. 第五阶段：Transformers、vLLM 和 GPU 推理优化
6. 第六阶段：MCP 扩展
7. 第七阶段：多模态能力

项目会按小阶段推进，每个阶段依次完成设计、实现、测试、文档同步和 Git 提交。
