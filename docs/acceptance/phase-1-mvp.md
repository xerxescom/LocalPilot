# LocalPilot 第一阶段 MVP 验收记录

- 验收状态：通过
- 项目版本：`0.1.0`
- 验收日期：2026-07-30
- 验收范围：本地非流式聊天、FastAPI、Web UI、Docker
- 手动验收：用户已确认本地运行和 Docker 运行均无问题

## 1. 验收结论

第一阶段已经形成完整的本地 LLM 应用闭环：

1. 浏览器发送当前会话消息和可选生成参数
2. FastAPI 校验 HTTP 请求
3. `ChatService` 通过 `LLMClient` 协议发起聊天用例
4. OpenAI-compatible Adapter 调用宿主机 Ollama
5. `qwen3:14b` 在 NVIDIA GPU 上完成推理
6. 非流式回答通过 API 返回 Web 页面

第一阶段架构定义的六项完成标准均已满足，可以作为第二阶段开发的稳定基线。

## 2. 完成标准与验收证据

| 完成标准 | 状态 | 验收证据 |
|---|---|---|
| FastAPI 启动并提供健康检查 | 通过 | `GET /health` 返回 `{"status":"ok"}` |
| `POST /chat` 完成非流式聊天 | 通过 | API、单元测试和真实模型调用均返回非空 assistant 消息 |
| 配置切换 OpenAI-compatible 后端 | 通过 | `base_url`、`api_key` 和 `model` 均由环境配置；适配器不包含 Ollama 专用协议 |
| Web 页面发送并展示回答 | 通过 | `/`、CSS、JavaScript 测试通过，浏览器手动验收通过 |
| Docker 访问宿主机推理服务 | 通过 | 容器通过 `host.docker.internal` 获得 `docker-final-ok` |
| 核心模块具有自动化测试 | 通过 | pytest、Ruff、Mypy 和 Dockerfile 静态检查全部通过 |

“支持 LM Studio 和其他 OpenAI-compatible API”在本阶段表示协议与配置兼容，不表示所有第三方后端都已完成真实冒烟测试。当前真实推理验收后端是 Ollama。

## 3. 架构链路回顾

```mermaid
flowchart LR
    Browser["浏览器 Web UI"] --> Route["FastAPI /chat"]
    Route --> Schema["Pydantic 请求 Schema"]
    Schema --> Service["ChatService"]
    Service --> Protocol["LLMClient Protocol"]
    Adapter["OpenAICompatibleLLMClient"] -. "实现" .-> Protocol
    Adapter --> Ollama["宿主机 Ollama"]
    Ollama --> GPU["RTX 4070 Ti SUPER"]
    Settings["LLMSettings"] --> Adapter
    Lifespan["FastAPI lifespan"] --> Adapter
    Fake["测试 FakeLLMClient"] -. "替换" .-> Protocol
```

依赖方向的关键点是：用例层依赖抽象协议，基础设施 Adapter 实现协议。`ChatService` 不依赖 Ollama 或 HTTPX2，这就是依赖倒置在当前项目中的实际落点。

### 3.1 为什么 Schema 不直接传给模型客户端

HTTP Schema 属于传输层，LLM 消息属于模型调用边界。显式转换可以避免：

- 修改 API 字段时意外破坏模型适配器
- 模型协议字段泄漏进外部 HTTP 契约
- 单元测试必须构造 FastAPI/Pydantic 对象

### 3.2 为什么 HTTP 客户端由 lifespan 管理

模型客户端内部持有异步 HTTP 连接池。应用启动时创建、关闭时释放，可以跨请求复用连接，同时明确资源所有权。每个请求重新创建客户端会增加连接建立开销，也更容易遗漏关闭。

### 3.3 为什么 `/health` 不检查 Ollama

`/health` 回答的是“LocalPilot API 进程是否存活”，不是“所有外部依赖是否就绪”。如果把模型冷启动绑进存活检查，Docker 可能在 Ollama 暂时不可用时反复重启一个本身正常的 API 容器。未来确有编排需要时，应增加独立的 readiness 检查。

### 3.4 为什么 Ollama 留在宿主机

当前机器已经验证 Ollama 能让 `qwen3:14b` 使用 `100% GPU`。MVP 把模型运行留在宿主机，可以避免同时引入 CUDA 镜像、NVIDIA Container Toolkit、模型卷和显存调度，把学习重点保持在 LLM 应用架构。

## 4. 模块职责基线

| 模块 | 当前职责 | 不应承担的职责 |
|---|---|---|
| `api/routes` | HTTP 路由、状态码映射、依赖获取 | 模型协议拼装、文件操作 |
| `api/schemas` | 请求响应校验和领域对象转换 | 调用模型、执行业务流程 |
| `services/chat.py` | 编排一次聊天用例 | 依赖具体模型厂商或 Web 框架 |
| `llm/base.py` | 定义业务需要的最小模型能力 | 包含 HTTP 实现细节 |
| `llm/openai_compatible.py` | 协议请求、响应解析和上游异常转换 | FastAPI 状态码、页面逻辑 |
| `core/config.py` | 环境配置、默认值和配置校验 | 创建长生命周期资源 |
| `main.py` | 应用装配和资源生命周期 | 聊天业务规则 |
| `web/` | 当前会话交互和纯文本展示 | 保存长期记忆、执行模型输出 |
| `Dockerfile` / `compose.yaml` | API/Web 运行环境和宿主机网络 | 管理 Ollama、模型文件或 GPU |

第二阶段新增代码如果无法明确归入某个职责边界，应先调整设计，而不是直接放进路由或 `main.py`。

## 5. 验证结果

### 5.1 自动化质量检查

```text
pytest: 41 passed, 1 skipped
Ruff: All checks passed
Mypy strict: no issues found in 33 source files
Dockerfile check: no warnings found
```

普通 pytest 中跳过的是需要显式开启的真实 Ollama 集成测试，这保证日常测试不依赖外部进程。真实模型链路由本地集成验证和 Docker 冒烟测试单独覆盖。

### 5.2 Docker 冒烟测试

```text
容器健康状态: healthy
Web 页面: HTTP 200
容器身份: uid=10001(localpilot) gid=10001(localpilot)
根文件系统: read-only
镜像大小: 54,746,797 bytes
聊天返回模型: qwen3:14b
聊天验证内容: docker-final-ok
Ollama Processor: 100% GPU
```

验收使用宿主机临时端口 8082，避免干扰已经监听 8081 的 Conda/Uvicorn 开发进程。验收容器和 Compose 网络已经清理，镜像 `localpilot:0.1.0` 保留。

## 6. 已知限制

以下内容是有意控制的 MVP 范围，不属于第一阶段缺陷：

| 限制 | 当前影响 | 后续处理阶段 |
|---|---|---|
| 只支持非流式响应 | 长回答完成前页面无法逐 token 展示 | 独立的流式接口切片 |
| 会话只保存在浏览器内存 | 刷新页面后历史消失 | Memory/持久化阶段 |
| 没有认证和多用户隔离 | 只适合本机可信环境 | 产生远程访问需求后设计 |
| `/health` 仅检查 API 存活 | 不表示 Ollama 已就绪 | 有编排需求时增加 readiness |
| Python 依赖使用兼容区间 | 不保证任意日期构建逐包完全一致 | CI/依赖锁定切片 |
| 只真实验收 Ollama | LM Studio 等后端仍需各自冒烟测试 | 接入对应后端时执行 |
| 没有指标、Tracing 和 token 成本统计 | 性能问题主要依赖日志排查 | 可观测性切片 |
| 容器没有文件目录挂载 | 暂时不能操作宿主机文件 | 第二阶段先设计安全边界 |

## 7. 第二阶段准入条件

进入文件工具与 Tool Calling 编码前，需要先完成以下设计决策：

1. 定义允许访问的文件根目录，禁止默认访问整块磁盘
2. 处理 `..`、绝对路径、符号链接和 Windows 大小写等路径逃逸问题
3. 区分只读工具与产生副作用的工具
4. 文件移动是否需要用户确认、冲突时如何处理、失败后如何恢复
5. Tool Schema 如何传给模型，以及不支持原生 Tool Calling 的后端如何降级
6. 工具执行结果、错误和审计信息如何返回 Agent Loop

这些问题完成需求分析和威胁建模后，才开始实现第一个文件工具。
