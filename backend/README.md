# 🏥 协和医疗影像诊断系统 - 后端服务

[![FastAPI](https://img.shields.io/badge/FastAPI-0.104+-green.svg)](https://fastapi.tiangolo.com)
[![Python](https://img.shields.io/badge/python-3.11-blue.svg)](https://python.org)
[![MySQL](https://img.shields.io/badge/MySQL-8.0+-orange.svg)](https://mysql.com)

## 📋 项目概述

基于 FastAPI 的医疗影像诊断系统后端服务，提供完整的 REST API 接口，支持用户认证、患者管理、影像上传（MinIO 对象存储）、AI 辅助诊断、报告管理等核心功能。

### ✨ 核心特性

- 🚀 **高性能**: 基于 FastAPI 和异步编程，支持高并发请求
- 🔒 **安全认证**: JWT + OAuth2 多角色权限管理，bcrypt 密码加密
- � **对象存储**: 影像文件通过 storage-service（Go）上传/下载到 MinIO，不依赖本地文件系统
- 🤖 **AI 集成**: 正位/侧位脊柱 X 光片 AI 分析，通过 object-mode 接口直接从 MinIO 取图
- 📖 **自动文档**: OpenAPI 3.0 + Swagger UI，完整的 API 文档
- 🧪 **测试**: pytest 框架，单元测试 + 集成测试

## 📁 目录结构

```
backend/
├── .env                         # 本地环境变量（不提交 Git）
├── pyproject.toml               # Python 依赖与工具配置
├── uv.lock                      # 可复现依赖锁文件
├── alembic.ini                  # 数据库迁移配置
├── app/
│   ├── main.py                  # FastAPI 应用入口 & 生命周期
│   ├── api/v1/
│   │   └── endpoints/
│   │       └── system/          # 前端错误上报兼容入口
│   ├── contexts/                # 按业务上下文组织的 DDD 模块
│   │   ├── access_control/      # 认证与用户访问控制
│   │   ├── imaging/             # 影像上传、文件管理、AI 诊断、标注
│   │   ├── patients/            # 患者管理
│   │   ├── reports/             # 报告管理
│   │   ├── system_management/   # 真实系统健康状态与指标
│   │   └── teams/               # 团队与邀请管理
│   ├── core/
│   │   ├── config/              # 分域配置（ai_settings, storage_settings …）
│   │   └── system/              # 请求上下文、异常、并发控制
│   ├── services/
│   │   ├── lib-go/              # Go 服务共享库
│   │   └── storage-service/     # Go 对象存储网关（独立微服务）
│   └── shared/
│       ├── database/            # SQLAlchemy session 管理
│       ├── logging/             # 标准输出、事件字段与敏感字段脱敏
│       └── storage/             # storage-service 客户端、模型与异常
├── alembic/versions/            # 数据库迁移脚本
└── tests/
    ├── unit/
    └── integration/
```

## 🚀 本地开发启动

### 前置依赖

| 依赖 | 说明 |
|---|---|
| Python 3.11 | 后端运行时版本 |
| uv 0.12+ | 依赖、虚拟环境与开发工具管理 |
| MySQL 8.0+ | 主数据库 |
| Docker | 运行 MinIO、storage-service、AI 服务 |

### 第一步：Python 环境

```bash
cd XieHe-System/backend

uv sync --frozen
```

### 第二步：依赖服务（Docker）

后端依赖三类外部服务，本地开发需要全部启动：

**MinIO（对象存储）**
```bash
# 如果本地已有 MinIO 实例（如 kg-minio），可直接复用
docker ps | grep minio
```

**storage-service（Go 网关）**
```bash
# 构建镜像（首次）
docker build \
  -f XieHe-System/backend/app/services/storage-service/Dockerfile \
  -t xiehe-storage-service:local \
  XieHe-System/backend/app/services/

# 启动（MINIO_INTERNAL_ENDPOINT 指向 MinIO 容器）
docker run -d \
  --name xiehe-storage-service-local \
  -p 8090:8090 \
  -e MINIO_INTERNAL_ENDPOINT=http://host.docker.internal:9000 \
  -e MINIO_ACCESS_KEY=minioadmin \
  -e MINIO_SECRET_KEY=minioadmin \
  -e STORAGE_SERVICE_ADDR=:8090 \
  -e STORAGE_SERVICE_TOKEN=dev-storage-service-token \
  xiehe-storage-service:local
```

**AI 模型服务（可选，仅 AI 分析功能需要）**

模型权重从 GitHub Releases 下载，详见 `XieHe-System/model/AI_HOST_DEPLOYMENT.md`。

```bash
# 正位模型（端口 8001）
docker build -t xiehe-ai-ap:local XieHe-System/model/ap/
docker run -d --name xiehe-ai-ap -p 8001:8001 \
  -e STORAGE_SERVICE_URL=http://host.docker.internal:8090 \
  -e STORAGE_SERVICE_TOKEN=dev-storage-service-token \
  xiehe-ai-ap:local

# 侧位模型（端口 8002）
docker build -t xiehe-ai-lat:local XieHe-System/model/lat/
docker run -d --name xiehe-ai-lat -p 8002:8002 \
  -e STORAGE_SERVICE_URL=http://host.docker.internal:8090 \
  -e STORAGE_SERVICE_TOKEN=dev-storage-service-token \
  xiehe-ai-lat:local
```

### 第三步：配置 .env

后端从 `backend/.env` 读取本地配置（见文件中的注释）。关键项：

```bash
# 数据库
DATABASE_URL=mysql+pymysql://root:password@127.0.0.1:3306/medical_imaging_system

# storage-service
STORAGE_SERVICE_URL=http://localhost:8090
STORAGE_SERVICE_TOKEN=dev-storage-service-token

# AI 服务（使用 localhost，避免系统代理干扰）
AI_AP_MEASUREMENT_OBJECT_URL=http://localhost:8001/api/measurement
AI_LAT_MEASUREMENT_OBJECT_URL=http://localhost:8002/api/measurement
```

> ⚠️ AI 服务 URL 必须使用 `localhost` 而非 `127.0.0.1`，否则在开启系统代理时 httpx 会将请求路由到代理导致连接失败。

### 第四步：数据库迁移

```bash
cd XieHe-System/backend
alembic upgrade head
```

当前共有 4 个迁移版本（0001 初始化 → 0004 影像团队可见性）。**每次拉取代码后都应执行此命令**，确保表结构与 ORM 模型一致。

### 第五步：启动后端

```bash
cd XieHe-System/backend
conda activate xiehe

# 如果本地开启了 HTTP 代理，需要排除 localhost
NO_PROXY=localhost,127.0.0.1 uv run uvicorn app.main:app --reload --host 0.0.0.0 --port 8080
```

**访问地址**

| 地址 | 说明 |
|---|---|
| http://localhost:8080 | API 服务 |
| http://localhost:8080/api/v1/docs | Swagger UI |
| http://localhost:8080/api/v1/redoc | ReDoc |
| http://localhost:8080/health | 健康检查 |

## 🔧 技术栈

| 层次 | 技术 |
|---|---|
| Web 框架 | FastAPI + Uvicorn |
| ORM / 迁移 | SQLAlchemy + Alembic |
| 数据库 | MySQL 8.0 |
| 对象存储 | MinIO（通过 storage-service Go 网关访问） |
| AI 推理 | 独立 Python 容器（ap / lat），CPU/GPU 均可 |
| 认证 | JWT（access + refresh token） |
| 测试 | pytest + pytest-asyncio + httpx |

## 📊 主要 API 端点

完整文档见 Swagger UI（启动后访问 `/api/v1/docs`）。

| 类别 | 端点 |
|---|---|
| 认证 | `POST /api/v1/auth/login` · `POST /api/v1/auth/refresh` |
| 患者 | `GET/POST /api/v1/patients` · `GET/PUT /api/v1/patients/{id}` |
| 影像上传 | `POST /api/v1/upload/initiate` · `POST /api/v1/upload/complete` |
| 影像文件 | `GET /api/v1/image-files` · `GET /api/v1/image-files/{id}` |
| AI 分析 | `POST /api/v1/image-files/{id}/ai/predict` |
| 标注 | `PUT /api/v1/image-files/{id}/annotation` |
| 报告 | `GET/POST /api/v1/reports` |
| 健康检查 | `GET /health` |

## 🧪 测试

```bash
cd XieHe-System/backend

# 全部测试
uv run pytest

# 单元测试
uv run pytest tests/unit/

# 集成测试
uv run pytest tests/integration/

# 覆盖率报告
uv run pytest --cov=app --cov-report=html

# 代码质量与类型检查
uv run ruff check .
uv run ruff format --check .
uv run mypy
```

##  生产部署

```bash
# 使用 Gunicorn + Uvicorn workers
uv run gunicorn app.main:app \
  -w 4 \
  -k uvicorn.workers.UvicornWorker \
  --bind 0.0.0.0:8080 \
  --timeout 60
```

## 应用日志

后端、AI Worker 和缩略图 Worker 通过 `app.shared.logging` 写入标准输出。Python 标准库负责级别过滤，`stellarmesh-logging` 负责格式化和结构化字段脱敏。Uvicorn、启动脚本和第三方库仍使用各自的输出格式。

在 `dotenv/.env.runtime` 中配置 `LOG_LEVEL`（默认 `INFO`，也支持 `DEBUG`、`WARNING`、`ERROR`）和 `LOG_FORMAT`（默认 `json`，本地可选 `pretty`）。Compose 修改配置后需要重建容器。以下命令在仓库根目录执行。

```bash
./scripts/compose.sh logs --tail=200 backend
./scripts/compose.sh logs -f backend ai-worker thumbnail-worker
./scripts/compose.sh logs --since=1h --no-log-prefix backend | grep -F '"level":"ERROR"'
```

排查接口故障时可用响应头 `X-Request-ID` 在日志中检索 `trace_id`。业务代码使用固定消息和必要的结构化字段，捕获异常时传入 `error=exc`。错误日志仅保留异常类型与栈帧位置。请勿把患者资料、令牌、签名链接或异常原文拼进消息，格式化器不会扫描消息正文。

```python
from app.shared.logging import LogLevel, logger

logger.emit_event(LogLevel.INFO, message="任务已入队", metadata={"task_id": 42})
```

这三个容器分别使用 Docker `local` 驱动，每个文件上限 `20m`，最多 5 个文件，轮转后压缩。保留时间取决于写入量。删除或重建容器前应导出仍需保留的日志。长期业务审计由业务数据独立保存，影像标注历史仍在 MySQL 中。

### 从旧部署升级

1. 核实旧日志接口和 Kafka 日志主题没有外部调用方或消费者，按需归档历史日志。新版无需额外的日志环境文件，旧的 `LOG_DIR` 配置不再生效。
2. 按正常流程构建并部署新版后端和两个 Worker，检查上面的日志命令以及 AI、缩略图任务。新部署仅初始化两个业务主题，保留已有 Kafka 数据。
3. 如旧容器仍在运行，先用 `docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' medical_logging_service` 核对所属项目，再用 `docker stop medical_logging_service` 和 `docker rm medical_logging_service` 单独下线它。保留原有的 `xiehe-system_logging_service_data` 卷，以便回查或回滚。不要用 `down -v` 清理历史日志，也不要批量删除同项目下的可选服务。

## 🛠️ 常见问题

### AI 预测返回 502

1. 确认 AI 容器正在运行：`docker ps | grep xiehe-ai`
2. 确认 `.env` 中 AI URL 使用 `localhost` 而非 `127.0.0.1`（系统代理会拦截后者）
3. 重启后端使新配置生效

### 数据库查询报错（列不存在）

执行迁移使表结构与代码对齐：
```bash
cd XieHe-System/backend
uv run alembic upgrade head
```

### 影像上传 502

storage-service 容器未运行，或 MinIO 地址配置不正确。检查：
```bash
docker logs xiehe-storage-service-local
curl http://localhost:8090/health
```

---

**注意**: `.env` 文件包含本地密钥，不要提交到 Git。
