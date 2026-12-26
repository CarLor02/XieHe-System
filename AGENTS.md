# XieHe-System 仓库约定

命令默认从仓库根目录执行。[主系统启动和运维入口](README.md)。

## 数据边界

- 后端用 `app.shared.logging` 记录结构化事件。日志、测试和提交中禁止出现真实患者资料、凭据或有效签名 URL。
- [数据库测试](backend/tests/README.md)会清空测试表。确认 `TEST_DATABASE_URL` 指向隔离库 `medical_imaging_system_test`。回填、恢复先在隔离环境验证。
- [影像与头像](docs/architecture/backend/immutable-object-storage.md)按库中桶名和完整对象键读取。换版写新键并保留历史引用。客户端使用预签名 URL 时不附带业务 Bearer。

## 按改动范围选入口

- [后端](backend/README.md)使用 Python 3.11。业务放在 `backend/app/contexts/<上下文>/`。纯规则放 `domain/`，用例、权限与事务编排放 `application/`，端口按职责拆分。ORM、仓储和外部适配放 `infrastructure/`。`interface/http/v1/` 的路由只处理鉴权依赖、请求、响应及错误映射。包级 `__init__.py` 只导出稳定入口，迁移后更新调用方并移除旧导入。
- [Web](frontend/README.md) 和 [Expo](mobile/README.md) 按 feature 组织。路由负责参数、鉴权和组合。跨端规则复用 `packages/` 的公开入口，跨 feature 走公开出口或 service。[查看器](docs/architecture/frontend/imaging/image-viewer/viewer-architecture.md)的测量、标注、AI 和报告流程放在对应功能模块。
- [API 契约](apiContract/README.md)由 FastAPI 离线导出。接口变更后运行 `npm run api:update`，一起提交 `apiContract/openapi.json` 与 `packages/xiehe-api-contracts/src/generated.ts`，不要手改生成物。
- [模型](model/README.md)的 AP 和 LAT 共用 `model/` 下的 Python 3.12 环境和锁文件。模型只接收影像 ID 和短期取图链接。
- 新增配置时核对使用方、`dotenv/.env.*.example`、`deploy_pc.sh` 和 Compose 的实际注入。部署说明更新到对应手册，一次性操作过程留在 Git 历史。

## 验证

按改动和受影响的调用方选择检查。修复本次引入的问题，未通过时说明命令、关键错误和影响。

| 改动 | 检查 |
| --- | --- |
| 后端 Python | 在 `backend/` 执行 `uv run ruff check .`、`uv run ruff format --check .`、`uv run mypy`。定向测试用 `uv run pytest --no-cov <测试路径>` |
| Web | `npm run type-check:web`、`npm run lint:web`、`npm run test:web`。路由、静态导出、Next 配置或大范围重构另跑 `npm run build:web` |
| 移动端 | `npm run type-check:mobile`、`npm run lint --workspace @xiehe/mobile`、`npm run test --workspace @xiehe/mobile` |
| 契约与共享包 | 契约变更跑 `npm run api:check`。按包选用 `npm run verify:api`、`npm run verify:core`（影像）或 `npm run verify:shared`（其他业务规则） |
| 模型 | 在 `model/` 执行 `uv run --locked --no-dev python -m unittest discover -s ap/tests`，按改动替换为 `lat/tests` 或 `shared/tests` |
| 部署 | `./scripts/compose.sh config --quiet` 检查主系统配置，容器行为有变化时实测相关服务 |

后端依赖与工具配置集中在 `backend/pyproject.toml`。在 `backend/` 用 `uv sync --frozen` 同步，改依赖后执行 `uv lock` 并提交锁文件。前端各 workspace 共用根目录 `package-lock.json`。
