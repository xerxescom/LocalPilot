# syntax=docker/dockerfile:1

# 固定 Python 补丁版本和官方镜像摘要，避免基础镜像标签更新后产生静默差异。
ARG PYTHON_IMAGE=python:3.12.13-slim-bookworm@sha256:d50fb7611f86d04a3b0471b46d7557818d88983fc3136726336b2a4c657aa30b

FROM ${PYTHON_IMAGE} AS builder

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_ROOT_USER_ACTION=ignore

WORKDIR /build

# 只复制构建项目所需的元数据和源码，其他本地文件由 .dockerignore 排除。
COPY pyproject.toml README.md ./
COPY src ./src

# wheelhouse 同时保存 LocalPilot 和全部运行依赖；BuildKit 缓存只服务于构建，
# 不会进入最终运行镜像。
RUN --mount=type=cache,target=/root/.cache/pip \
    python -m pip wheel --wheel-dir /wheels .


FROM ${PYTHON_IMAGE} AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_ROOT_USER_ACTION=ignore

WORKDIR /app

# 固定 UID/GID 便于以后挂载受控目录，并避免应用以 root 身份运行。
RUN groupadd --gid 10001 localpilot \
    && useradd --uid 10001 --gid localpilot --no-create-home \
        --shell /usr/sbin/nologin localpilot

COPY --from=builder /wheels /wheels
RUN python -m pip install --no-index --find-links=/wheels localpilot==0.1.0 \
    && rm -rf /wheels

USER 10001:10001

EXPOSE 8081

# 健康检查只验证 LocalPilot 进程，不把 Ollama 暂时不可用误判为 API 容器崩溃。
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8081/health', timeout=2).close()"]

CMD ["python", "-m", "uvicorn", "localpilot.main:app", "--host", "0.0.0.0", "--port", "8081"]
