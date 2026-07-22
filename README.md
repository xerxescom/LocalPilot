# LocalPilot

LocalPilot 是一个以本地大语言模型为核心的个人桌面智能助手。项目将按照真实工程流程逐步实现本地聊天、文件工具、RAG 知识库、Agent、模型部署优化、MCP 和多模态能力。

## 当前进度

项目目前处于 **第一阶段：MVP**。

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

下一步将把模型适配器装配进 FastAPI，并实现 `POST /chat`。当前暂未开放该接口。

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

`environment.yml` 发生变化后更新环境：

```powershell
conda env update --name LocalPilot --file environment.yml --prune
```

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

## 启动 API

开发模式启动：

```powershell
conda activate LocalPilot
uvicorn localpilot.main:app --app-dir src --reload
```

健康检查：

```powershell
Invoke-RestMethod http://127.0.0.1:8000/health
```

预期响应：

```json
{
  "status": "ok"
}
```

交互式 API 文档位于 `http://127.0.0.1:8000/docs`。`--reload` 只用于本地开发，生产运行不会启用代码自动重载。

## 架构文档

- [第一阶段 MVP 架构](docs/architecture/phase-1-mvp.md)

## 后续路线

1. 第一阶段：本地 LLM 聊天、FastAPI、Web UI、Docker
2. 第二阶段：文件工具与 Tool Calling
3. 第三阶段：PDF、Markdown、TXT 本地知识库 RAG
4. 第四阶段：Agent Loop、Planner、Memory、LangGraph
5. 第五阶段：Transformers、vLLM 和 GPU 推理优化
6. 第六阶段：MCP 扩展
7. 第七阶段：多模态能力

项目会按小阶段推进，每个阶段依次完成设计、实现、测试、文档同步和 Git 提交。
