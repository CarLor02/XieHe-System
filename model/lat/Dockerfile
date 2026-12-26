# syntax=docker/dockerfile:1.7
# Spine Scoliosis Analysis API - Docker Image
FROM python:3.12-slim-bookworm

COPY --from=ghcr.io/astral-sh/uv:0.12.10 /uv /usr/local/bin/uv

ENV UV_PYTHON_DOWNLOADS=never \
    UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    PATH="/app/.venv/bin:$PATH"

# Set working directory
WORKDIR /app

# Install system dependencies. AP and lateral images share the compatible apt cache.
RUN --mount=type=cache,id=xiehe-model-apt-cache,target=/var/cache/apt,sharing=locked \
    --mount=type=cache,id=xiehe-model-apt-lib,target=/var/lib/apt,sharing=locked \
    rm -f /etc/apt/apt.conf.d/docker-clean && \
    echo 'Binary::apt::APT::Keep-Downloaded-Packages "true";' > /etc/apt/apt.conf.d/keep-cache && \
    apt-get update && apt-get install -y \
    libgl1 \
    libglib2.0-0 \
    libsm6 \
    libxext6 \
    libxrender1 \
    libgomp1

# Both services install the same locked runtime before copying service code.
COPY pyproject.toml uv.lock .python-version ./
RUN --mount=type=cache,id=xiehe-model-uv,target=/root/.cache/uv,sharing=locked \
    uv sync --locked --no-dev --no-install-project

# Copy application code
COPY shared/ ./shared/
COPY lat/ ./lat/

# 权重已随服务目录复制，构建失败时保留正在运行的旧服务。
RUN python -c "from lat.config import CORNER_MODEL_PATH, CFH_MODEL_PATH; from shared.infrastructure.weights import require_weights; require_weights(CORNER_MODEL_PATH, CFH_MODEL_PATH)"

ENV YOLO_CONFIG_DIR=/tmp \
    MPLCONFIGDIR=/tmp/matplotlib

# Expose port
EXPOSE 8002

# Health check
HEALTHCHECK --interval=5s --timeout=5s --start-period=30s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://localhost:8002/health', timeout=3).close()"

# Run the application
CMD ["uvicorn", "lat.interfaces.http.app:app", "--host", "0.0.0.0", "--port", "8002"]
