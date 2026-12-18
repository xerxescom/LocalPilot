# LocalPilot Docker 部署与运维指南

## 容器运行边界
LocalPilot 容器以 UID/GID 10001 的非 root 用户运行，根文件系统默认只读（read-only），仅 `/tmp` 挂载为受限内存盘。

## 宿主机模型连接
容器内通过 `http://host.docker.internal:11434/v1` 访问宿主机上的 Ollama 服务，默认端口为 `8081`。

## 环境变量
- `LOCALPILOT_FILE_ROOT_PATH`: 授权工作区绝对路径（默认不启用）。
- `LOCALPILOT_AGENT_MAX_STEPS`: Agent 最大推理步数，默认为 `5`。
- `LOCALPILOT_AGENT_TRACE_LOG_PATH`: 可选 JSONL Trace 落盘路径。
