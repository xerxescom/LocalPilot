# LocalPilot 第一阶段 MVP 架构

- 状态：已实现并验收
- 设计日期：2026-07-22
- 验收日期：2026-07-30
- 阶段：Phase 1 / MVP

## 1. 目标

第一阶段要建立一个可以持续演进的最小闭环：用户在浏览器输入消息，FastAPI 接收并校验请求，通过统一的 LLM 接口调用本地模型，最后把回答返回页面。

完成标准：

- FastAPI 能够启动并提供健康检查
- `POST /chat` 能够完成一次非流式聊天
- 同一套业务代码能通过配置切换 Ollama、LM Studio 和其他 OpenAI-compatible API
- Web 页面能够发送消息并展示回答
- 应用能够通过 Docker 运行并访问宿主机推理服务
- 核心模块具有单元测试和必要的集成测试

## 2. 本阶段不解决的问题

为了先理解一次 LLM 调用的完整链路，本阶段明确不实现：

- 对话持久化和数据库
- 用户认证和多用户隔离
- 文件操作与 Tool Calling
- RAG、Embedding 和向量数据库
- Agent Loop、Planner、Memory 和 LangGraph
- MCP
- 图片、音频等多模态输入
- 流式响应
- 在应用容器内运行或管理 GPU 模型

这些能力需要建立在稳定的模型调用边界之上，提前加入会使问题定位和学习成本显著增加。

## 3. 已确认的架构决策

| 决策 | 选择 | 原因 |
|---|---|---|
| Python 环境 | Miniconda `LocalPilot` | 与本机现有开发方式一致，便于后续管理 PyTorch 等 AI 依赖 |
| Python 版本 | 3.12 | 兼顾现代类型系统、FastAPI 生态与后续 AI 库兼容性 |
| Web 框架 | FastAPI | 异步 I/O、类型校验和 OpenAPI 支持适合模型 API 服务 |
| 首个推理后端 | Ollama | 本机已经安装并验证 GPU 推理正常 |
| 主模型 | `qwen3:14b` | 中文、通用推理、代码和后续工具调用能力较均衡 |
| 模型协议 | OpenAI-compatible Chat Completions | Ollama、LM Studio 和其他兼容服务可共享一个适配器 |
| 响应方式 | 非流式 | 先验证请求、适配器、异常映射和完整响应链路 |
| Web 技术 | 原生 HTML、CSS、JavaScript | MVP 无需引入 Node.js 构建链，减少无关复杂度 |
| Web 部署 | FastAPI 同源托管静态文件 | 避免 MVP 阶段的跨域和双服务部署问题 |
| 会话状态 | 无状态 | 前端在每次请求中提交需要的消息历史，暂不引入数据库 |

### 3.1 模型运行基线

当前本地基线：

- 模型：`qwen3:14b`
- 量化：Q4_K_M
- 模型文件大小：约 9.3GB
- GPU：NVIDIA GeForce RTX 4070 Ti SUPER 16GB
- 系统内存：32GB
- 验证结果：`ollama ps` 显示 `100% GPU`

尽管模型声明支持更长上下文，MVP 的应用侧对话历史预算先控制在约 8K tokens。模型权重之外还需要 KV Cache 和运行时显存，上下文预算必须根据实际显存和延迟测试逐步调整。

## 4. 总体架构

```mermaid
flowchart LR
    UI["浏览器 Web UI"] -->|"POST /chat"| API["FastAPI API 层"]
    API --> SERVICE["ChatService"]
    SERVICE --> PORT["LLMClient 接口"]
    PORT --> ADAPTER["OpenAI-compatible 适配器"]
    ADAPTER --> OLLAMA["Ollama"]
    ADAPTER --> LMSTUDIO["LM Studio"]
    ADAPTER --> OTHER["其他兼容 API"]
```

职责边界：

- Web UI：收集输入、维护当前页面的消息历史、展示加载状态和回答
- API 层：HTTP 参数校验、状态码和响应序列化
- ChatService：执行聊天用例，不依赖具体模型厂商
- LLMClient：定义应用需要的模型能力
- LLM Adapter：把领域消息转换为上游协议并解析结果
- 推理服务：加载模型并执行 token 推理

## 5. 建议目录结构

```text
LocalPilot/
├── src/
│   └── localpilot/
│       ├── main.py
│       ├── api/
│       │   ├── dependencies.py
│       │   ├── routes/
│       │   │   ├── chat.py
│       │   │   └── health.py
│       │   └── schemas/
│       │       └── chat.py
│       ├── services/
│       │   └── chat.py
│       ├── llm/
│       │   ├── base.py
│       │   ├── openai_compatible.py
│       │   └── factory.py
│       ├── core/
│       │   ├── config.py
│       │   ├── exceptions.py
│       │   └── logging.py
│       └── web/
│           ├── index.html
│           └── assets/
│               ├── app.js
│               └── styles.css
├── tests/
│   ├── unit/
│   └── integration/
├── docs/
│   └── architecture/
├── environment.yml
├── .env.example
├── .dockerignore
├── Dockerfile
├── compose.yaml
├── pyproject.toml
└── README.md
```

`api`、`services` 和 `llm` 分别表示传输层、用例层和基础设施边界。MVP 不引入完整的领域驱动目录和 Repository 层，避免只有形式而没有实际业务价值的抽象。

## 6. LLM 抽象

聊天业务只依赖一个最小接口：

```text
LLMClient.chat(messages, options) -> ChatResult
```

该边界使用以下实现方式：

- `ChatMessage`、`ChatOptions`、`ChatResult` 使用不可变且带 `slots` 的 dataclass，表达与 HTTP 和厂商无关的领域数据
- `LLMClient` 使用 Python `Protocol` 定义结构化类型，不要求具体客户端继承某个基类
- `ChatService` 只负责编排聊天用例和调用前校验，不解析厂商响应
- 测试 Fake 放在 `tests/`，不会进入生产包

第一阶段只有一个 `OpenAICompatibleLLMClient` 实现。Ollama、LM Studio 和其他兼容服务通过配置使用同一实现，而不是复制三套客户端代码。

适配器直接使用 `httpx2.AsyncClient` 调用 `/v1/chat/completions`，而不引入厂商 SDK：

- 请求与响应字段的转换在项目中清晰可见，便于学习和排查兼容性问题
- 一个异步客户端复用连接池，应用关闭时再统一释放
- 请求固定发送 `stream: false`，符合第一版非流式约束
- 超时、连接失败、非成功状态码和无效响应分别转换为应用内部异常
- 单元测试通过 `MockTransport` 模拟上游，不依赖本机必须运行 Ollama

当前只使用兼容实现的共同字段。OpenAI 官方 Chat Completions 已将 `max_tokens` 标记为弃用并推荐 `max_completion_tokens`，但 Ollama 等本地兼容服务仍广泛支持 `max_tokens`；MVP 暂时保留 `ChatOptions.max_tokens -> max_tokens` 映射，后续通过兼容性测试再扩展厂商能力，而不是把差异泄露到 `ChatService`。

应用层不能接触以下信息：

- 上游 URL 拼接规则
- API Key 和认证头
- 上游 SDK 响应对象
- 厂商特有异常

如果后续需要 Ollama 原生 API 或特定模型能力，再新增适配器，不修改 `ChatService`。

## 7. API 契约

### 7.1 健康检查

```http
GET /health
```

`/health` 只表示 LocalPilot 应用进程可用，不强制模型已经加载，避免 Docker 健康检查与大模型冷启动耦合。

### 7.2 聊天

```http
POST /chat
Content-Type: application/json
```

请求示例：

```json
{
  "messages": [
    {"role": "system", "content": "你是 LocalPilot。"},
    {"role": "user", "content": "请介绍你自己。"}
  ],
  "model": null,
  "temperature": 0.7
}
```

响应示例：

```json
{
  "message": {
    "role": "assistant",
    "content": "我是运行在本地模型之上的 LocalPilot。"
  },
  "model": "qwen3:14b",
  "usage": null
}
```

约束：

- `model` 为空时使用服务端默认模型
- 第一阶段只接受 `system`、`user` 和 `assistant` 消息
- `base_url` 和 `api_key` 不能由浏览器请求指定
- 第一阶段返回完整 JSON，不返回 SSE 流
- API 层最多接受 64 条消息，单条最多 8,000 字符，总历史最多 32,000 字符
- `max_tokens` 必须在 1 到 8,192 之间，`temperature` 必须在 0 到 2 之间
- 所有 Schema 禁止未知字段，前端字段拼写错误直接返回 422

Schema 提供到领域模型的显式转换方法，路由不会把 Pydantic 对象直接传入 LLM Adapter。这样 HTTP 契约变化和模型协议变化分别被限制在传输层与适配器层。

OpenAPI 使用两组 Request Body 示例分别说明“省略可选字段”和“显式覆盖生成参数”。运行时环境变量可能改变默认模型，因此不能把当前 `qwen3:14b` 配置写成 `model` 字段的静态 Schema 默认值；字段说明应明确指出 `model` 回退到服务端配置，而 `temperature` 和 `max_tokens` 省略时不发送给上游。

### 7.3 Web 聊天界面

FastAPI 在 `/` 返回 `index.html`，并在 `/assets` 同源托管 JavaScript 和 CSS。资源位于 `src/localpilot/web` 且通过 setuptools package data 声明，避免安装 Wheel 或改变工作目录后丢失静态文件。

浏览器仅维护当前页面会话：

- 成功发送的 user 消息和成功返回的 assistant 消息进入后续 `/chat` 历史
- 刷新或点击“清空当前对话”会丢弃页面内状态
- 可选生成设置为空时不进入请求 JSON
- 请求期间锁定输入和设置，避免重复并发提交
- 模型回答使用 `textContent` 作为纯文本渲染，不执行模型产生的 HTML

第一版不引入 Markdown 渲染、消息持久化、流式 token 展示或前端框架。它们分别需要内容清洗、数据库、SSE 和构建链等新的设计边界，应在当前闭环稳定后独立推进。

## 8. 配置

配置只从环境变量和 `.env` 文件读取，`.env` 不进入 Git：

```text
LOCALPILOT_LLM_BASE_URL=http://127.0.0.1:11434/v1
LOCALPILOT_LLM_API_KEY=ollama
LOCALPILOT_LLM_MODEL=qwen3:14b
LOCALPILOT_LLM_TIMEOUT_SECONDS=120
```

当前无需 `provider` 配置：三个目标后端使用的是同一种协议，`base_url`、`api_key` 和 `model` 已足够完成切换。只有未来引入 Ollama 原生 API 等不同协议时，才需要选择不同适配器。

Ollama 本机运行顺序：

```powershell
ollama serve
ollama run qwen3:14b
```

Windows 本地开发通过 `scripts/start-dev.ps1` 统一管理启动顺序：脚本先调用 Ollama 健康接口，未运行时在后台执行 `ollama serve`，就绪后再通过 `conda run --name LocalPilot` 启动前台 Uvicorn。`scripts/start-dev.cmd` 是兼容 Windows Execution Policy 的薄启动入口，只对当前 PowerShell 子进程使用 Bypass，不修改持久系统配置。脚本退出时只停止自己创建的 Ollama 进程，不会关闭用户原本已经运行的服务。默认 API 端口为 8081，以避开当前开发机上 ComfyUI 使用的 8000。

应用直接在宿主机运行时，默认连接 `127.0.0.1:11434`。应用运行在 Docker 容器时，不能使用容器自己的 `127.0.0.1` 访问宿主机，而应使用：

```text
http://host.docker.internal:11434/v1
```

Linux Docker 环境通过 Compose 的 `host-gateway` 映射提供相同主机名。

### 8.1 思考模型的输出预算

`qwen3:14b` 的 reasoning 内容也会消耗 `max_tokens`。真实集成测试曾使用 128 token 上限，模型响应为 `finish_reason=length`，全部 token 用于 reasoning，最终 `content` 为空。适配器会拒绝空 assistant 消息并映射为 502，这是对不完整上游结果的保护。

MVP 默认不主动设置 `max_tokens`，由模型服务使用其默认输出预算。后续如果开放“思考强度”配置，需要先验证 Ollama、LM Studio 和其他兼容后端对 `reasoning_effort` 的支持差异，再决定它属于通用 `ChatOptions` 还是厂商扩展参数。

## 9. Python 环境和依赖管理

项目采用“Python 包契约 + Conda 开发环境”两层依赖声明。两者看起来有少量重复，但服务对象不同：

- `pyproject.toml` 的 `[project].dependencies` 描述 LocalPilot 安装后运行所必需的包，并写入 Wheel 的 `Requires-Dist` 元数据。Docker、pip 安装和后续发布均以此为基础。
- `[project.optional-dependencies].dev` 描述 pytest、Ruff、Mypy 等只在开发阶段使用的工具，避免生产安装无谓携带测试工具。
- `environment.yml` 固定环境名为 `LocalPilot`，由 Conda 优先安装 Python 3.12、运行依赖和开发工具，最后由 pip editable 安装当前项目。

`pydantic` 虽然也是 FastAPI 的依赖，但 LocalPilot 自己直接导入并使用它，因此必须直接声明，不能依赖某个上游包“顺便安装”。这是直接依赖原则：代码直接使用的第三方包，应出现在自身依赖契约中。

版本使用“已验证的最低版本 + 下一个不兼容边界”的兼容区间。它能阻止明显的跨版本破坏，但并不等价于精确 lock 文件。第一阶段先保证安装契约正确；Docker 与 CI 阶段再结合镜像构建验证，决定是否增加平台相关锁定。

editable 安装只在环境中记录源码位置，修改 `src/` 后立即生效，适合本地开发。LocalPilot 可以像普通已安装包一样被 Uvicorn 导入，启动命令不再需要用 `--app-dir src` 临时修改模块搜索路径。依赖或项目元数据变化时仍需重新执行 `conda env update --name LocalPilot --file environment.yml --prune`。

## 10. Docker 运行设计

第一阶段只容器化 LocalPilot API、Web 静态资源和 Python 运行依赖。Ollama 进程、模型文件与 GPU 推理继续留在宿主机，因此 LocalPilot 镜像：

- 不使用 CUDA 基础镜像，也不申请 Docker GPU 设备
- 不安装 Ollama，不复制或挂载模型目录
- 不挂载项目源码，不使用 Uvicorn `--reload`
- 通过 `host.docker.internal:11434` 调用宿主机 Ollama

`Dockerfile` 使用 builder 和 runtime 两个阶段。builder 根据 `pyproject.toml` 构建 LocalPilot 及全部运行依赖的 wheelhouse；runtime 只从 wheelhouse 离线安装，不保留构建环境。基础镜像固定为官方 `python:3.12.13-slim-bookworm` 的多平台摘要，避免同名标签更新造成无提示漂移。Python 依赖仍是兼容版本区间，完整的逐包锁定留给后续 CI 可复现性切片。

运行阶段使用 UID/GID 10001 的 `localpilot` 用户。Compose 进一步启用：

- 只读根文件系统和容量受限的 `/tmp`
- `no-new-privileges`
- 仅绑定宿主机 `127.0.0.1:8081`
- `init` 进程和 10 秒优雅停止时间
- Linux 所需的 `host.docker.internal:host-gateway` 映射

当前没有任何目录挂载。第二阶段文件工具需要访问本地文件时，必须先定义授权根目录、只读/可写边界和路径逃逸防护，再增加最小范围挂载，不能直接把整个宿主机磁盘交给容器。

镜像 `HEALTHCHECK` 只调用 `/health`，用于判断 FastAPI 进程是否存活。它不探测 Ollama，也不触发模型加载；模型服务不可用继续由 `/chat` 返回 503/504。这是存活检查与外部依赖就绪状态的区分，后续如果编排系统确实需要 readiness，再单独设计 `/ready`。

Compose 默认读取 `LOCALPILOT_API_PORT` 覆盖宿主机端口，并使用 `LOCALPILOT_DOCKER_LLM_BASE_URL` 覆盖容器专用模型地址。特意不直接复用宿主机的 `LOCALPILOT_LLM_BASE_URL=http://127.0.0.1:11434/v1`，避免把宿主机回环地址错误带进容器。

## 11. 运行时与资源管理

FastAPI 启动时创建一个可复用的异步 LLM 客户端，并在应用关闭时释放连接池。不能为每次 `/chat` 请求创建新的 HTTP 客户端，否则会增加连接建立开销并使资源回收更困难。

具体装配使用 FastAPI `lifespan`：启动阶段创建 `LLMSettings`、`OpenAICompatibleLLMClient` 和 `ChatService`，再把服务保存到 `app.state`；请求通过依赖函数取得服务。测试使用 `dependency_overrides` 替换该依赖，因此可以验证完整 HTTP 契约而不访问真实模型。

第一版为非流式调用，页面请求流程如下：

1. Web UI 显示“正在生成”状态
2. FastAPI 校验消息和选项
3. ChatService 调用 LLMClient
4. Adapter 请求 Ollama 的兼容接口
5. 完整回答生成后一次性返回
6. Web UI 把 assistant 消息加入历史

## 12. 异常与安全边界

统一错误映射：

| 场景 | HTTP 状态码 |
|---|---:|
| 请求字段或消息不合法 | 422 |
| 模型服务不可连接 | 503 |
| 模型生成超时 | 504 |
| 上游返回无法解析的响应 | 502 |

安全原则：

- API Key 只来自服务端环境变量
- 不允许请求动态指定任意模型服务 URL
- 日志不记录 API Key
- 默认不完整记录用户对话内容
- LocalPilot 和 Ollama 默认只面向本机或受信网络

## 13. 测试策略

### 单元测试

- 使用 Fake LLMClient 测试 ChatService
- 测试请求和响应 schema
- 测试配置默认值及必填项
- 测试上游异常到应用异常的转换

### API 测试

- 使用替代依赖调用 `/health` 和 `/chat`
- 测试成功、校验失败、模型不可用和超时场景
- 验证 `/`、JavaScript 和 CSS 能由 FastAPI 同源返回
- 自动化测试不依赖本机必须安装 Ollama

### 集成测试

- 单独标记需要 Ollama 的测试
- 验证 `qwen3:14b` 能返回非空回答
- 验证模型名和角色映射正确
- 集成测试不作为普通单元测试的前置条件
- 只有设置 `LOCALPILOT_RUN_OLLAMA_TESTS=1` 才运行真实 Ollama 测试

### Docker 冒烟测试

- 容器能够启动
- `/health` 返回 200
- 容器能够通过 `host.docker.internal` 调用宿主机 Ollama
- 浏览器页面能够完成一次聊天
- 容器使用非 root 用户和只读根文件系统
- `ollama ps` 仍显示宿主机模型使用 `100% GPU`

## 14. 实施切片

第一阶段按照独立实现、测试、更新文档和提交的方式完成以下核心切片：

1. `docs: define phase one MVP architecture`
2. `chore: initialize Python project structure`
3. `feat: add FastAPI application and health endpoint`
4. `feat: add LLM client abstraction`
5. `feat: add OpenAI-compatible LLM adapter`
6. `feat: implement OpenAI-compatible chat endpoint`
7. `feat: add minimal chat web interface`
8. `build: declare project dependencies`
9. `build: add Docker runtime`

架构允许未来增加流式接口，但第一阶段不会为了预留能力提前实现 SSE、异步生成器或流式 Tool Call 聚合。
