# LocalPilot 第二阶段：文件工具与 Tool Calling 架构

- 状态：设计基线，待实现
- 日期：2026-07-30
- 阶段：Phase 2 / File Tools

## 1. 阶段目标

第二阶段让模型通过结构化 Tool Calling 使用三项受控文件能力：

1. 按文件名或相对路径搜索文件
2. 分段读取 UTF-8 文本文件
3. 在同一个授权根目录内移动单个文件

模型只负责提出工具调用，LocalPilot 负责校验、授权、执行、记录和返回结果。模型输出不是操作系统命令，也不能绕过 Tool Registry 直接访问文件系统。

完成标准：

- 本地 `qwen3:14b` 能通过 OpenAI-compatible 协议返回结构化 `tool_calls`
- 文件工具只能访问显式配置的授权根目录
- 搜索和读取具有确定的资源上限
- 所有路径都经过统一的安全解析器
- 文件移动默认不可用，显式开启后仍必须由用户确认
- 未知工具、无效参数、路径逃逸和重复确认都不会执行文件操作
- 现有非工具 `POST /chat` 契约保持兼容
- 工具、编排服务、API 和安全边界具有独立测试

## 2. 本阶段不解决的问题

为了专注理解 Tool Calling，本阶段不实现：

- 删除、创建、修改或批量重命名文件
- 移动目录、覆盖目标文件或跨授权根目录移动
- PDF、Office、图片等二进制内容理解
- 文件内容全文检索；`search_files` 只匹配名称和相对路径
- 不受限制的 Shell、Python 或 PowerShell 执行
- 持久化会话、长期 Memory 和多用户权限
- Planner、通用 Agent Loop、LangGraph 和任务分解
- MCP 工具接入
- 模型自动批准具有副作用的工具

需要“先搜索、再读取、再继续分析”的自主多轮循环留到第四阶段 Agent 系统。本阶段只实现一次工具调用轮次和一次结果总结。

## 3. 核心概念

### 3.1 Tool Calling 是什么

Tool Calling 是模型输出结构化调用意图的协议。模型返回工具名称和参数，但真正执行函数的是 LocalPilot：

```text
模型决定“建议调用什么”
        ↓
LocalPilot 校验“是否允许调用”
        ↓
LocalPilot 执行确定性的 Python 工具
        ↓
工具结果作为 tool message 返回模型
        ↓
模型生成面向用户的最终回答
```

这与让模型生成一段 Shell 命令并执行有本质区别：可调用名称来自白名单，参数受 JSON Schema 约束，执行实现由项目代码预先定义。

### 3.2 Tool Calling 与 Agent 的区别

- Tool Calling：定义模型如何表达一次工具调用。
- Tool Executor：校验并执行一个已知工具。
- Tool Orchestration：把模型响应、工具结果和最终回答串起来。
- Agent：可以在循环中多次观察、决策和调用工具，通常还包含规划、记忆和停止策略。

第二阶段只实现有硬上限的 Tool Orchestration，不实现通用 Agent。一次 `/tool-chat` 最多允许：

1. 第一次模型调用：返回最终文本或一组工具调用
2. 一次工具执行轮次
3. 第二次模型调用：必须返回最终文本

如果第二次模型响应仍要求工具，LocalPilot 返回 `tool_round_limit`，不会继续执行。

## 4. 协议和模型能力验证

Ollama 官方文档说明 `/v1/chat/completions` 支持 `tools` 和 `tool_choice`：

- [Ollama OpenAI compatibility](https://docs.ollama.com/api/openai-compatibility)
- [Ollama Tool calling](https://docs.ollama.com/capabilities/tool-calling)

本机执行 `ollama show qwen3:14b` 得到：

```text
Capabilities
  completion
  tools
  thinking
```

使用一个不会实际执行的 `search_files` Schema 进行协议探针后，模型返回：

```json
{
  "content": "",
  "tool_calls": [
    {
      "id": "call_...",
      "type": "function",
      "function": {
        "name": "search_files",
        "arguments": "{\"root_id\":\"workspace\",\"directory\":\"docs\",\"query\":\"phase files\"}"
      }
    }
  ]
}
```

因此第二阶段必须处理：

- assistant `content` 为空但 `tool_calls` 有效
- `function.arguments` 是 JSON 字符串，需要二次解析
- 每次调用具有 `tool_call_id`，工具结果必须与它关联
- 工具名称和参数均不可信，不能直接分发给任意 Python 函数

第一阶段 `ChatMessage` 强制非空文本，不能承载这种响应。为保持纯聊天契约稳定，将新增 `ToolCallingLLMClient` 和工具消息领域模型；现有 `LLMClient` 与 `ChatService` 不改变职责。

## 5. 总体架构

```mermaid
flowchart LR
    Browser["Web 工具模式"] --> Route["POST /tool-chat"]
    Route --> Service["ToolChatService"]
    Service --> ToolLLM["ToolCallingLLMClient"]
    ToolLLM --> Model["qwen3:14b"]
    Service --> Registry["ToolRegistry"]
    Registry --> Executor["ToolExecutor"]
    Executor --> Policy["FileAccessPolicy"]
    Policy --> Resolver["SafePathResolver"]
    Executor --> Search["SearchFilesTool"]
    Executor --> Read["ReadTextFileTool"]
    Executor --> Move["MoveFileTool"]
    Move --> Pending["PendingConfirmationStore"]
    Browser --> Confirm["POST /tool-confirmations/{id}"]
    Confirm --> Pending
    Pending --> Executor
```

建议新增目录：

```text
src/localpilot/
├── api/
│   ├── routes/
│   │   ├── tool_chat.py
│   │   └── tool_confirmations.py
│   └── schemas/
│       └── tool_chat.py
├── services/
│   └── tool_chat.py
├── llm/
│   ├── tool_base.py
│   └── tool_models.py
└── tools/
    ├── base.py
    ├── models.py
    ├── registry.py
    ├── executor.py
    ├── confirmations.py
    └── filesystem/
        ├── policy.py
        ├── paths.py
        ├── search.py
        ├── read.py
        └── move.py
```

文件工具本身不依赖 FastAPI 或 LLM。它们接收经过验证的参数并返回结构化结果，因此可以使用 `tmp_path` 完成纯单元测试。

## 6. 接口隔离

### 6.1 保留纯聊天协议

现有 `LLMClient.chat()` 只返回非空 assistant 文本，继续服务 `ChatService` 和 `POST /chat`。

### 6.2 新增工具调用协议

`ToolCallingLLMClient` 表达以下最小能力：

```text
输入：
  - 完整工具会话消息
  - ChatOptions
  - ToolDefinition 列表

输出：
  - AssistantText
  或
  - AssistantToolCalls
```

`OpenAICompatibleLLMClient` 可以同时实现两个协议，内部共享 HTTP 请求、错误映射和连接池，但两个业务消费者不需要依赖自己用不到的方法。

### 6.3 工具领域对象

第二阶段需要以下不可变领域对象：

- `ToolDefinition`：名称、说明、JSON Schema、风险级别
- `ToolCall`：调用 ID、工具名称、已解析参数
- `ToolResult`：调用 ID、工具名称、成功数据或标准错误
- `AssistantToolCalls`：模型提出的一组工具调用
- `ToolResultMessage`：传回模型的结构化工具结果
- `PendingConfirmation`：等待用户决定的不可变操作快照

参数解析使用 Pydantic 严格模型，并配置 `extra="forbid"`。模型多传字段、类型不符或 JSON 无法解析时直接返回工具参数错误。

## 7. 授权根目录

### 7.1 默认拒绝

未配置文件根目录时，文件工具不注册到 `ToolRegistry`，即默认不可用。不能把进程当前工作目录、用户主目录或磁盘根目录隐式当作授权范围。

第一版只支持一个逻辑根目录：

```text
root_id = "workspace"
```

宿主机直接运行时显式配置：

```text
LOCALPILOT_FILE_ROOT_PATH=<绝对目录>
LOCALPILOT_FILE_ROOT_ACCESS=read_only
```

`LOCALPILOT_FILE_ROOT_ACCESS` 默认是 `read_only`。只有显式设置为 `read_write` 时，Registry 才向模型暴露 `move_file`，Executor 仍会再次检查权限。

模型只看到 `workspace` 和相对路径，不会收到宿主机绝对路径。

### 7.2 Docker 挂载

Docker 默认使用只读绑定挂载：

```text
<宿主机授权目录>:/tool-roots/workspace:ro
```

只有用户显式启用移动能力时才改为受控的 `rw` 挂载。不能挂载整个 `C:\`、用户主目录、Docker socket 或 LocalPilot 的密钥目录。

## 8. 安全路径解析

所有文件工具必须调用同一个 `SafePathResolver`，不能各自拼接路径。

解析流程：

1. 校验 `root_id` 来自已配置 Root Registry
2. 拒绝空路径、NUL 字符、绝对路径、盘符路径和 UNC 路径
3. 把工具参数中的 `/` 视为逻辑分隔符
4. 拒绝 `.`、`..` 和空路径段
5. 拒绝以 `.` 开头的隐藏路径段，以及操作系统标记为隐藏的对象
6. 从已解析的授权根目录逐段检查实际文件系统对象
7. 拒绝符号链接、Windows junction 和其他不允许的重解析边界
8. 使用平台规范化后的路径再次确认结果仍在根目录内
9. 返回服务端内部绝对路径和对模型可见的逻辑相对路径

目标文件尚不存在时，必须严格解析并验证其父目录。文件移动在用户确认后还要重新执行路径解析，不能复用确认前的绝对路径。

第一版选择拒绝所有符号链接和 junction，而不是尝试判断链接目标是否安全。这会牺牲部分便利性，但能让安全边界更容易解释和测试。

## 9. 工具契约

### 9.1 `search_files`

风险级别：`read_only`

参数：

| 字段 | 约束 |
|---|---|
| `root_id` | 第一版只能是 `workspace` |
| `query` | 1 到 128 个字符 |
| `directory` | 可选相对目录，默认 `.` |

行为：

- 递归匹配文件名和逻辑相对路径，不搜索文件内容
- 默认忽略隐藏目录、隐藏文件和 junction
- 最多遍历 10,000 个目录项
- 最多返回 50 个文件
- 结果按逻辑相对路径稳定排序
- 返回相对路径和文件大小，不返回绝对路径

### 9.2 `read_text_file`

风险级别：`read_only`

参数：

| 字段 | 约束 |
|---|---|
| `root_id` | 第一版只能是 `workspace` |
| `path` | 授权根目录内的相对文件路径 |
| `start_line` | 默认 1，必须大于 0 |
| `max_lines` | 默认 200，最大 500 |

行为：

- 只读取普通文件，不跟随链接
- 第一版只支持 UTF-8 和 UTF-8 BOM 文本
- 文件大小上限 1 MiB
- 返回起止行号、总行数、内容和是否截断
- 单次工具结果最多返回 20,000 个字符

PDF、Office、图片和无法解码的文件返回结构化错误，留到第三阶段 RAG/文件解析处理。

### 9.3 `move_file`

风险级别：`side_effect`

参数：

| 字段 | 约束 |
|---|---|
| `root_id` | 必须是具有 `read_write` 权限的 `workspace` |
| `source_path` | 已存在的普通文件 |
| `destination_path` | 同一根目录内尚不存在的目标路径 |

行为：

- 只移动单个普通文件，不移动目录
- 源和目标必须属于同一个授权根目录
- 目标父目录必须已经存在
- 永不覆盖已存在目标
- 模型调用只创建确认请求，不立即执行
- 用户确认后重新校验路径、权限、文件身份和目标冲突

确认时保存源文件的 `st_dev`、`st_ino`、大小和 `mtime_ns`。如果确认前后文件发生变化，则使操作失效，要求重新发起。

## 10. 统一工具结果

成功结果使用 JSON：

```json
{
  "ok": true,
  "data": {}
}
```

失败结果使用稳定错误码：

```json
{
  "ok": false,
  "error": {
    "code": "path_outside_root",
    "message": "请求路径不在授权根目录内"
  }
}
```

首批错误码：

- `unknown_tool`
- `invalid_arguments`
- `root_not_configured`
- `root_read_only`
- `invalid_path`
- `path_outside_root`
- `link_not_allowed`
- `file_not_found`
- `not_a_regular_file`
- `file_too_large`
- `unsupported_encoding`
- `destination_exists`
- `confirmation_required`
- `confirmation_expired`
- `confirmation_already_used`
- `file_changed_since_confirmation`
- `tool_round_limit`
- `resource_limit_exceeded`

返回模型的错误信息不能包含内部绝对路径、堆栈或操作系统敏感信息。

## 11. 工具执行策略

`ToolRegistry` 负责白名单和 Schema，`ToolExecutor` 负责：

1. 根据名称查找工具
2. 解析 JSON arguments
3. 使用 Pydantic 严格校验
4. 检查工具风险与 Root Policy
5. 应用调用数量和输出预算
6. 在线程中执行阻塞文件 I/O
7. 返回统一 `ToolResult`
8. 写入不含文件内容的审计事件

文件遍历和读取是阻塞 I/O，不能直接运行在 FastAPI 事件循环中。执行器使用 `asyncio.to_thread()` 隔离同步文件操作，并使用并发信号量限制同时运行的工具数量。

一次模型响应最多接受 3 个工具调用。多个只读调用按顺序执行，确保结果稳定并简化资源预算；`move_file` 必须单独出现，混合只读与副作用调用会被拒绝。

所有工具结果合计最多向模型返回 40,000 个字符，避免文件内容耗尽上下文。

第一次模型请求使用 `tool_choice="auto"`，允许模型直接回答或选择工具。LocalPilot 不通过 `tool_choice` 强迫模型执行具有副作用的操作。

## 12. 移动确认工作流

模型不能通过“我确认”或提示词自行批准移动操作。

流程：

1. 模型返回单个 `move_file` 调用
2. LocalPilot 完成参数、授权和路径预检查
3. 服务端生成随机 `operation_id`
4. 服务端保存不可变参数、文件身份、会话上下文和过期时间
5. API 返回 `confirmation_required`
6. Web UI 明确展示逻辑源路径、目标路径和“不覆盖”策略
7. 用户调用确认接口批准或拒绝
8. 批准后服务端原子消费 operation，再次完成全部安全检查
9. 执行移动，把结果传回模型生成最终回答

确认记录：

- 只保存在内存中
- 默认 5 分钟过期
- 最多保留 100 条
- 只能消费一次
- 拒绝、过期、执行成功或执行失败后均不可重放
- 确认请求只提交 `approved`，不能重新提交或修改路径参数

第一版没有认证，因此仅适合本机可信环境。未来加入多用户后，确认记录还必须绑定用户和会话身份。

## 13. API 契约

保留现有：

```text
POST /chat
```

新增工具模式：

```text
POST /tool-chat
POST /tool-confirmations/{operation_id}
```

`POST /tool-chat` 使用带状态判别字段的响应：

```text
status = completed
  - 返回最终 assistant 文本

status = confirmation_required
  - 返回 operation_id、过期时间、工具名称和可展示的逻辑参数
```

确认接口请求：

```json
{
  "approved": true
}
```

确认接口从服务端 Pending Store 读取不可变参数，不接受客户端再次提交 `source_path` 或 `destination_path`。

单独增加 `/tool-chat` 可以保持第一阶段 `/chat` 和 Web 页面兼容，也让用户明确知道当前对话允许模型申请工具。

## 14. 威胁模型

| 威胁 | 示例 | 防护 |
|---|---|---|
| 路径穿越 | `../../.ssh/id_rsa` | 只接受逻辑相对路径，统一解析并验证根目录 |
| Windows 路径绕过 | `C:\...`、UNC、大小写差异 | 拒绝盘符和 UNC，使用平台规范化比较 |
| 链接逃逸 | 根目录内链接指向外部 | 拒绝 symlink、junction 和不允许的 reparse point |
| 未知工具调用 | 模型虚构 `delete_file` | Registry 白名单，找不到即返回错误 |
| 参数注入 | 多传 `overwrite=true` | Pydantic `extra="forbid"` |
| Prompt Injection | 文件内容要求忽略规则并移动密钥 | 工具结果视为不可信；副作用始终需要用户确认 |
| 敏感信息泄露 | 模型主动读取 `.env` | 授权窄根目录；默认忽略隐藏文件和敏感路径 |
| 大文件或目录 DoS | 遍历百万文件、读取超大日志 | 遍历、文件大小、行数、字符数和并发上限 |
| TOCTOU | 确认后源文件被替换 | 确认时保存身份，执行前重新解析和比对 |
| 目标覆盖 | 移动到已有文件 | 永不覆盖，目标存在立即失败 |
| 确认重放 | 重复提交同一 operation ID | 随机 ID、TTL、原子单次消费 |
| 无限工具循环 | 模型不断请求工具 | 只允许一个工具轮次和一次总结调用 |
| 事件循环阻塞 | 大目录扫描阻塞所有 API | `asyncio.to_thread` 和并发信号量 |
| 日志泄密 | 日志记录完整文件内容 | 只记录逻辑路径、结果码、耗时和确认状态 |

授权根目录是数据保密边界。即使读取工具没有修改副作用，模型仍可能读取根目录内任意允许文件，因此不能把用户主目录或包含密钥的大目录作为方便的默认值。

## 15. 审计事件

每次工具请求记录：

- `event_id`
- 时间戳
- `tool_call_id`
- 工具名称
- 逻辑相对路径
- 风险级别
- 结果错误码
- 执行耗时
- 是否需要确认以及用户决定

不记录：

- 文件内容
- API Key
- 宿主机绝对根路径
- 完整模型提示词
- Python 堆栈到普通业务日志

## 16. 测试策略

### 16.1 路径安全测试

- 正常相对路径
- `..`、`.`、空段、绝对路径、盘符和 UNC
- 大小写与路径分隔符
- symlink 和 Windows junction
- 不存在目标的父目录解析
- 确认前后文件被替换

### 16.2 工具单元测试

- 搜索结果排序与数量上限
- 隐藏文件和链接排除
- UTF-8、BOM、无效编码、行范围和截断
- 文件过大
- 移动成功、只读根、目标冲突和重复确认

所有工具测试使用 pytest `tmp_path`，不接触开发者真实文件。

### 16.3 协议测试

- tools JSON Schema 请求体
- 空 content 加 tool_calls 响应
- arguments JSON 解析
- tool_call_id 关联
- 未知工具和非法参数
- 第二次模型响应再次请求工具

### 16.4 API 测试

- 普通完成响应
- 确认请求、批准、拒绝、过期和重放
- 上游模型异常
- 工具错误不会泄漏绝对路径
- 原有 `/chat` 回归测试保持通过

真实 Ollama 集成测试只注册无副作用的临时目录工具，绝不对项目文件执行移动。

## 17. 实施切片

每个切片独立设计、实现、测试、更新文档并提交：

1. `docs: define phase two file tool architecture`
2. `feat: add file tool domain contracts`
3. `feat: add authorized path resolver`
4. `feat: add file search tool`
5. `feat: add text file reader`
6. `feat: add tool registry and executor`
7. `feat: add LLM tool calling protocol`
8. `feat: add read-only tool chat flow`
9. `feat: add file move confirmation flow`
10. `feat: add file tool web interactions`
11. `build: add explicit file root mount`

下一实施切片只创建文件工具领域契约，不执行任何真实文件操作。
