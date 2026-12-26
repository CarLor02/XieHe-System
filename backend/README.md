# 🏥 协和医疗影像诊断系统 - 后端服务

[![FastAPI](https://img.shields.io/badge/FastAPI-0.104+-green.svg)](https://fastapi.tiangolo.com)
[![Python](https://img.shields.io/badge/python-3.11-blue.svg)](https://python.org)
[![MySQL](https://img.shields.io/badge/MySQL-8.0+-orange.svg)](https://mysql.com)

## 📋 项目概述

基于 FastAPI 的医疗影像诊断系统后端服务，提供完整的 REST API 接口，支持用户认证、患者管理、影像上传（MinIO 对象存储）、AI 辅助诊断、报告管理等核心功能。

### ✨ 核心特性

- 🚀 **高性能**: 基于 FastAPI 和异步编程，支持高并发请求
- 🔒 **安全认证**: JWT + OAuth2 多角色权限管理，bcrypt 密码加密
- 后端通过 `stellarmesh-objectstorage` 读写私有桶，浏览器使用短期签名链接。
- 🤖 **AI 集成**: 正位/侧位脊柱 X 光片 AI 分析，使用短期签名链接读取原图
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
│   └── shared/
│       ├── database/            # SQLAlchemy session 管理
│       ├── logging/             # 标准输出、事件字段与敏感字段脱敏
│       └── storage/             # S3 客户端生命周期与分片签名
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
| Docker | 运行基础设施及可选 AI 服务 |

### 第一步：Python 环境

```bash
cd XieHe-System/backend

uv sync --frozen
```

### 第二步：依赖服务（Docker）

先按[部署说明](../docs/deployment/deploy_ai_service.md)配置独立应用账号和签名入口。从仓库根目录执行以下命令。

```bash
./scripts/compose.sh up -d mysql redis minio-init kafka-init
./scripts/compose.sh ps -a
```

### 第三步：本地应用配置

配置加载器读取 `dotenv/.env.*`。在宿主机直接运行后端时，使用进程环境变量覆盖 Compose 内网地址。以下示例假定宿主机可以直连映射到本机的 MinIO 和模型。同样需要按实际映射设置 `DATABASE_URL`、`REDIS_STATE_URL` 和 Kafka 地址。

```bash
export STORAGE_ENDPOINT=http://127.0.0.1:9000
export MINIO_PUBLIC_ENDPOINT=http://127.0.0.1:9000
export STORAGE_AI_ENDPOINT=http://127.0.0.1:9000
export AI_AP_MEASUREMENT_OBJECT_URL=http://127.0.0.1:8001/api/measurement
export AI_LAT_MEASUREMENT_OBJECT_URL=http://127.0.0.1:8002/api/measurement
```

模型容器中不能用回环地址访问宿主机，独立部署时请按模型服务器实际可达的地址配置双方的 `STORAGE_AI_ENDPOINT`。

### 第四步：数据库迁移

```bash
cd XieHe-System/backend
alembic upgrade head
```

**每次拉取代码后都应执行此命令**，确保表结构与 ORM 模型一致。

### 第五步：启动后端

```bash
cd XieHe-System/backend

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
| 对象存储 | MinIO（Stellarmesh Python SDK） |
| AI 推理 | 独立 Python 容器（ap / lat），CPU/GPU 均可 |
| 认证 | JWT（access + refresh token） |
| 测试 | pytest + pytest-asyncio + httpx |

## 📊 主要 API 端点

完整文档见 Swagger UI（启动后访问 `/api/v1/docs`）。

| 类别 | 端点 |
|---|---|
| 认证 | `POST /api/v1/auth/login` · `POST /api/v1/auth/refresh` |
| 患者 | `GET/POST /api/v1/patients` · `GET/PUT /api/v1/patients/{id}` |
| 影像上传 | `POST /api/v1/upload/sessions` · `POST /api/v1/upload/sessions/{session_id}/complete` |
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
2. 确认后端能访问模型、模型能访问指定的签名入口，且双方的 `STORAGE_AI_ENDPOINT` 一致。
3. 重启后端使新配置生效

### 数据库查询报错（列不存在）

执行迁移使表结构与代码对齐：
```bash
cd XieHe-System/backend
uv run alembic upgrade head
```

### 影像上传 502

检查 `./scripts/compose.sh logs --tail=30 minio-init`，确认应用账号授权成功。核对后端内网端点、浏览器访问端点和桶名，参见[部署排错](../docs/deployment/deploy_ai_service.md#验收与排错)。

---

**注意**: `.env` 文件包含本地密钥，不要提交到 Git。
