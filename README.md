# 协和医疗影像诊断系统

面向脊柱 X 光片的影像管理与测量系统。支持患者和团队管理、影像上传、正侧位 AI 测量、手动标注及报告生成。Web 与 Expo 移动端共享 HTTP 契约和影像规则。

## 启动主系统

在仓库根目录使用 Docker 和 Docker Compose。按 [Compose 脚本](scripts/compose.sh)列出的服务域，从 [dotenv 模板](dotenv/)准备本地 `.env.*` 文件，替换占位符并限制文件权限。已有部署保留项目名、数据卷、桶名和凭据。

1. 配置 [MySQL 与状态 Redis](docs/deployment/database.md)，确保后端连接探测与数据库 URL 指向同一个库。
2. 配置 [MinIO 私有桶、应用账号和签名地址](docs/deployment/deploy_ai_service.md#对象存储配置)。浏览器和移动端需能访问公开签名入口，模型需能访问单独配置的取图入口。
3. **单机默认一起启动正位和侧位模型**。先放好 [4 个模型权重文件](model/README.md#权重与推理约定)。使用外接模型或开发机没有权重时，在 `dotenv/.env.runtime` 的 `COMPOSE_PROFILES` 中移除 `ai`，按[部署手册](docs/deployment/deploy_ai_service.md#独立部署或关闭本地模型)设置或清空两个模型地址。
4. 按[前端配置](frontend/README.md#本地开发)设置浏览器可达的 API 根地址，核对[宿主机端口](dotenv/.env.ports.example)。完成配置后构建并启动。

```bash
./scripts/compose.sh config --quiet
./scripts/compose.sh build
./scripts/compose.sh up -d --wait
./scripts/compose.sh ps -a
```

`minio-init` 和 `kafka-init` 是一次性任务，成功后以 0 退出。后端启动时自动执行 Alembic 迁移。常用端口为 Web 3030、后端 8080 和 MinIO 控制台 9001，实际绑定见 `dotenv/.env.ports`。通过后端的 `/health` 检查服务。

日常发布可执行 `./deploy.sh`（先备份本地配置并拉取 main）或 `./scripts/docker_start_all.sh`（使用当前代码）。它们和 `deploy_pc.sh` 的常规部署共用增量更新流程。构建成功才执行 `up --wait`，随后重载 Nginx 并通过其代理检查数据库就绪接口。更新失败会返回非零，已经更新的容器不会自动回滚。先用 `./scripts/compose.sh ps -a` 和 `logs` 排查，无需先停止整套服务。

[默认配置](dotenv/.env.runtime.example)下，`ai-ap` 和 `ai-lat` 只在 Compose 内网提供服务。可用 `./scripts/compose.sh logs -f ai-ap ai-lat ai-worker` 查看模型和批量任务日志。生产环境可设置 `COMPOSE_PROFILES=ai,monitoring` 启用 [Uptime Kuma](docs/deployment/monitoring.md)，并另行安装[在线备份定时任务](docs/deployment/online-backup.md)。

## 运行架构

```mermaid
flowchart LR
    Web[Web 浏览器] --> Frontend[Nginx 与静态页面]
    Web --> API[FastAPI]
    Mobile[Expo 移动端] --> API
    Frontend -->|同源 API 代理| API
    API --> DB[(MySQL)]
    API -->|认证状态与清理租约| Redis[(Redis)]
    API -->|上传与对象管理| S3[(MinIO 私有桶)]
    API -->|批量测量和缩略图任务| Kafka[(Kafka)]
    Kafka --> AI[AI Worker]
    Kafka --> Thumb[缩略图 Worker]
    AI --> DB
    Thumb --> DB
    Thumb -->|读原图和写缩略图| S3
    API -->|单张测量| Models[AP 与 LAT 模型]
    AI -->|批量测量| Models
    Models -->|签名 GET| Frontend
    Web -->|签名 PUT 和 GET| Frontend
    Mobile -->|签名 PUT 和 GET| Frontend
    Frontend -->|对象代理| S3
```

图中采用 Nginx 代理两个私有桶的部署方式。后端和 Worker 使用 `stellarmesh-objectstorage`。模型按请求获取 120 秒有效的原图链接。应用日志写到标准输出，由 Docker 在各容器内轮转。

## 开发入口

| 工作 | 说明 |
| --- | --- |
| 后端 | [FastAPI、Python 3.11、uv、业务上下文与测试](backend/README.md) · [数据库设计](docs/architecture/database/database-design.md) |
| Web | [Next.js 与 React 开发](frontend/README.md) · [影像中心](docs/architecture/frontend/imaging/imaging-architecture.md) · [标注查看器](docs/architecture/frontend/imaging/image-viewer/viewer-architecture.md) |
| 移动端 | [Expo 运行与真机调试](mobile/README.md) · [应用架构](docs/architecture/mobile/expo-architecture.md) |
| 接口与公共包 | [OpenAPI、客户端 SDK 与生成检查](apiContract/README.md) · [跨端业务规则](docs/architecture/frontend/shared-business-core.md) · [共享影像规则](docs/architecture/frontend/imaging/image-viewer/shared-imaging-core.md) |
| 模型与数据导出 | [Python 3.12、权重与本地批量测量](model/README.md) · [导出已保存的 LabelMe 标注](docs/internal-scripts/export_labelme_dataset_by_filenames.md) |
| 业务规则 | [团队加入与审批](docs/business-logic/team/team-join-request-workflow.md) · [标注与关键点绑定](docs/business-logic/image-view/measurement-keypoint-binding-rules.md) |
| 扫描机 | [可选的本地 DICOM 索引服务](communication/README.md) |
| 协作 | [开发规则](AGENTS.md) · [许可证](LICENSE) |

## 维护与排障

| 任务 | 操作入口 |
| --- | --- |
| 部署与构建 | [镜像排错与 MinIO 离线导入](docs/deployment/build-troubleshooting.md) · [容器及跨机部署](docs/deployment/deploy_ai_service.md) |
| 检查服务 | [日志检索与轮转](backend/README.md#应用日志) · [数据库版本和 Redis 状态](docs/deployment/database.md) |
| 上传和批量任务 | [过期会话对账](docs/architecture/backend/image-upload-sessions.md#检查和修复过期会话) · [缩略图回填](docs/architecture/backend/image-thumbnails.md#分批回填) · [AI 队列与重试](docs/architecture/backend/image-batch-import/image-batch-import-pipeline.md) |
| 对象与恢复 | [历史版本和只读对账](docs/architecture/backend/immutable-object-storage.md) · [备份设计](docs/architecture/backend/online-backup.md) · [服务器备份与恢复](docs/deployment/online-backup.md) |
| 可选存储 | [RustFS 并行验证与切换](docs/deployment/rustfs.md)，默认业务存储为 MinIO |

本系统仅供学习和研究使用，不应直接用于临床诊断。任何医疗决策都应由合格的医疗专业人员做出。
