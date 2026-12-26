# FastAPI 后端

后端使用 Python 3.11 和 uv，依赖及工具配置见 [pyproject.toml](pyproject.toml)。[HTTP API 契约](../apiContract/README.md)由 FastAPI 离线导出。路由从 [app/api/v1/api.py](app/api/v1/api.py) 挂载。

## 本地开发

完整服务建议按[主系统启动说明](../README.md#启动主系统)使用 Compose。后端、AI Worker 与缩略图 Worker 共用后端镜像。单独调试 Python 进程时，先从仓库根目录准备依赖和[服务配置](../docs/deployment/deploy_ai_service.md#对象存储配置)。

```bash
(cd backend && uv sync --frozen)
./scripts/compose.sh build minio
./scripts/compose.sh up -d mysql redis minio-init kafka-init
./scripts/compose.sh ps -a
```

[配置加载器](app/core/config/base.py)读取 `dotenv/.env.*`，进程环境变量可以覆盖容器地址。在宿主机上设置[开发库和状态 Redis](../docs/deployment/database.md)连接。Compose 默认只在内网公布 `kafka:9092`，宿主机进程需要可达的 Kafka 地址和对应的 advertised listener。使用默认网络时在容器内运行 API 和 Worker。

以下示例假定开发进程和模型都能直连本机映射的 MinIO，浏览器也运行在本机。独立容器和跨机模型要按[部署手册](../docs/deployment/deploy_ai_service.md)改用双方可达的签名入口。

```bash
export REDIS_STATE_URL=redis://127.0.0.1:6380/0
export STORAGE_ENDPOINT=http://127.0.0.1:9000
export MINIO_PUBLIC_ENDPOINT=http://127.0.0.1:9000
export STORAGE_AI_ENDPOINT=http://127.0.0.1:9000
export AI_AP_MEASUREMENT_OBJECT_URL=http://127.0.0.1:8001/api/measurement
export AI_LAT_MEASUREMENT_OBJECT_URL=http://127.0.0.1:8002/api/measurement
```

确认已设置指向开发库的 `DATABASE_URL` 与开发环境的 `KAFKA_BOOTSTRAP_SERVERS`，并确保 8080 端口空闲。

```bash
cd backend
uv run alembic upgrade head
ENVIRONMENT=development NO_PROXY=localhost,127.0.0.1 uv run uvicorn app.main:app --reload --host 127.0.0.1 --port 8080
```

访问 `http://127.0.0.1:8080/health` 检查服务。非生产环境提供 `/api/v1/docs` 和 `/api/v1/redoc`。

## 业务上下文

[app/contexts/](app/contexts/) 内各模块按领域、应用、基础设施和接口分层。路由处理鉴权、解析与响应映射，应用用例编排业务流程。仓储和外部服务适配由基础设施层实现，见[持久化边界](../docs/architecture/database/database-design.md)。

| 模块 | 职责和约束 |
| --- | --- |
| [access_control](app/contexts/access_control/) | 用户、角色、认证与头像。刷新令牌、黑名单和 API Key 使用[状态 Redis](../docs/deployment/database.md#状态-redis) |
| [patients](app/contexts/patients/) | 列表、详情及影像筛选通过请求级 `AsyncSession` 直接查询 MySQL。档案摘要、完整档案和导出由独立仓储读取，未挂载公开档案路由 |
| [teams](app/contexts/teams/) | 搜索、成员、[申请与审批](../docs/business-logic/team/team-join-request-workflow.md)和邀请按请求查库，命令仓储负责校验、写入和提交。成员列表每次核实查看者资格，移除成员后再次访问返回 403。影像通过 `TeamAccessService` 读取管理和分配权限，复用影像请求的数据库会话 |
| [dashboard](app/contexts/dashboard/) | `overview` 与 `stats` 复用同一只读用例，组合患者和当前身份可见的影像统计。前端根据患者和待处理影像生成待办 |
| [imaging](app/contexts/imaging/) | 上传、可见性、标注、测量、批量导入与缩略图。API 和 Worker 通过 [Stellarmesh 存储客户端](app/shared/storage/) 访问私有桶 |
| [object_lifecycle](app/contexts/object_lifecycle/) | 处理保留期限、过期对象扫描和清理。默认只读，任务通过 Redis 租约协调 |
| [reports](app/contexts/reports/) | 报告记录与测量报告生成 |
| [system_management](app/contexts/system_management/) 与 [model_management](app/contexts/model_management/) | 系统配置、健康检查与模型管理 |

## 应用日志

API 和两个 Worker 通过 [app.shared.logging](app/shared/logging/) 写入标准输出。Python 标准库过滤级别，`stellarmesh-logging` 格式化并脱敏结构化字段。`dotenv/.env.runtime` 中的 `LOG_LEVEL` 默认为 `INFO`，也支持 `DEBUG`、`WARNING`、`ERROR`。`LOG_FORMAT` 默认为 `json`，本地可用 `pretty`。修改后需重新创建容器。

```bash
./scripts/compose.sh logs --tail=200 backend
./scripts/compose.sh logs -f backend ai-worker thumbnail-worker
./scripts/compose.sh logs --since=1h --no-log-prefix backend | grep -F '"level":"ERROR"'
```

用响应头 `X-Request-ID` 检索 `trace_id`。业务日志使用固定消息和必要的结构化字段，捕获异常时传 `error=exc`，只记录异常类型和栈帧位置。不要将患者资料、令牌、签名链接或异常原文拼入消息，格式化器不会扫描消息正文。

```python
from app.shared.logging import LogLevel, logger

logger.emit_event(LogLevel.INFO, message="任务已入队", metadata={"task_id": 42})
```

Uvicorn、启动脚本和第三方库有各自的输出。API、AI Worker 和缩略图 Worker 默认关闭 `DEBUG` 和 `DEBUG_SQL`。提高 `LOG_LEVEL` 或开启通用 `DEBUG` 都不会打开 SQL 回显。

仅当 `ENVIRONMENT=development` 且 `DEBUG_SQL=true` 时，[同步和异步引擎](app/shared/database/session.py)才回显 SQL。仅在隔离开发库临时使用，例如从 `backend/` 启动 `ENVIRONMENT=development DEBUG_SQL=true uv run uvicorn app.main:app --port 8080`。两个引擎始终隐藏 SQLAlchemy 绑定参数。直接写进 SQL 文本的值仍可能出现在日志中，查询应使用参数绑定。

API、两个 Worker 和正侧位模型容器各自使用 Docker `local` 驱动，每个文件最多 `20m`，最多 5 个文件，轮转后压缩。重建容器前先导出要保留的日志。长期标注审计随业务数据保存在 MySQL。

## 维护与测试

| 任务 | 操作入口 |
| --- | --- |
| 上传中断、重复完成 | [过期会话对账](../docs/architecture/backend/image-upload-sessions.md#检查和修复过期会话) |
| 缩略图缺失或版本落后 | [恢复扫描与分批回填](../docs/architecture/backend/image-thumbnails.md#恢复机制) |
| 批量任务停滞 | [Kafka、重试和版本校验](../docs/architecture/backend/image-batch-import/image-batch-import-pipeline.md) |
| 上传、下载或模型取图失败 | [签名端点和错误排查](../docs/deployment/deploy_ai_service.md#验收与排错) |
| 历史对象与孤立对象 | [生命周期与只读对账](../docs/architecture/backend/immutable-object-storage.md#生命周期与只读对账) |

先按[测试说明](tests/README.md)准备独立的 `medical_imaging_system_test` 数据库。集成测试会清空测试表。以下命令从仓库根目录开始，按改动选择测试范围。

```bash
cd backend
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest tests/unit --no-cov
uv run pytest tests/integration --no-cov
```
