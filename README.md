# 🏥 医疗影像诊断系统 (Medical Imaging Diagnosis System)

[![License](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.12+-blue.svg)](https://python.org)
[![Next.js](https://img.shields.io/badge/Next.js-15.5-black.svg)](https://nextjs.org)
[![React](https://img.shields.io/badge/React-19.0-blue.svg)](https://reactjs.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.104+-green.svg)](https://fastapi.tiangolo.com)
[![MySQL](https://img.shields.io/badge/MySQL-8.0+-orange.svg)](https://mysql.com)

面向脊柱 X 光片的 AI 辅助分析系统，支持正位/侧位影像上传（MinIO 对象存储）、AI 自动测量、手动标注、报告生成等功能。

RustFS 1.0.0 的并行部署和样本验证见 [部署说明](docs/deployment/rustfs-parallel.md)；当前业务连接仍使用 MinIO。

生产环境的 MySQL 与影像备份需要单独部署。参阅[在线备份架构](docs/architecture/backend/online-backup.md)和[服务器部署、检查与恢复手册](docs/deployment/online-backup.md)。

## 📋 项目概述

本系统是一个完整的医疗影像诊断解决方案，包含：

- 🖼️ **影像管理**: DICOM 格式影像的上传、存储、查看
- 🤖 **AI 诊断**: 集成深度学习模型进行智能诊断
- 📊 **报告生成**: 自动生成和编辑诊断报告
- 👥 **用户管理**: 多角色权限管理（医生、技师、管理员）
- 📈 **数据统计**: 诊断数据分析和统计报表

## 🏗️ 系统架构

```
协和医疗影像诊断系统
├── 前端 (Next.js 15.5 + React 19 + TypeScript)
│   ├── 影像查看器 (Cornerstone.js + DICOM 解码)
│   ├── 标注画布 (Fabric.js + Konva)
│   ├── 数据可视化 (Chart.js + Recharts)
│   └── 状态管理 (Redux Toolkit + Zustand + TanStack Query)
├── 后端 (Python 3.11 + FastAPI)
│   ├── REST API 服务
│   ├── Stellarmesh 对象存储 SDK
│   └── AI 推理代理 (调用 ap / lat 服务)
├── MinIO                         # 影像文件对象存储
├── AI 推理服务 (Python + YOLO)
│   ├── ap (正位, :8001)   # Cobb 角等脊柱正位指标
│   └── lat (侧位, :8002)      # SVA/PI 等脊柱侧位指标
├── communication (可选)           # 扫描机本地 DICOM 文件索引服务
├── mobile (React Native + Expo) # Android + iOS 移动端
├── 数据库层
│   └── MySQL 8.0+                # 主数据库
└── 安全层
    ├── JWT + OAuth2 认证
    ├── bcrypt 密码加密
    └── CORS 跨域配置
```

### 数据库设计

系统使用 Alembic 管理迁移。活跃核心表：

| 模块 | 核心表 |
|---|---|
| 用户 | `users`, `roles`, `permissions`, `departments`, `user_roles`, `role_permissions` |
| 患者 | `patients`, `patient_visits` |
| 影像 | `image_files`（含 `storage_bucket`/`object_key`）, `image_annotations`, `ai_tasks` |
| 报告 | `diagnostic_reports`, `report_templates`, `report_findings`, `report_revisions` |
| 系统 | `system_configs`, `system_logs`, `notifications` |

> `studies` / `series` / `instances` 已废弃，仅保留向后兼容。新功能使用 `image_files`。

## 📁 项目结构

```
XieHe-System/
├── 📁 frontend/          # Web 前端 (Next.js 15.5 + React 19 + TypeScript)
│   ├── app/             # App Router 页面入口
│   ├── components/      # 共享 React 组件
│   ├── services/        # API 调用层（按业务域分组）
│   ├── hooks/           # 自定义 React Hooks
│   ├── lib/             # axios 客户端、日志工具
│   ├── types/           # TypeScript 类型定义
│   ├── i18n/            # 国际化
│   └── docs/            # 前端专项文档
├── 📁 backend/           # 后端服务 (Python 3.11 + FastAPI)
│   ├── app/
│   │   ├── api/v1/      # REST API 路由与处理器
│   │   ├── core/        # 系统配置、请求上下文与异常处理
│   │   ├── shared/      # 数据库、状态 Redis、消息队列、日志与存储客户端
│   │   └── contexts/    # 领域、应用用例、持久化与接口
│   ├── alembic/         # 数据库迁移脚本
│   └── tests/           # 单元测试 + 集成测试
├── 📁 model/             # AI 推理服务
│   ├── ap/       # 正位脊柱分析（端口 8001）
│   ├── lat/          # 侧位脊柱分析（端口 8002）
│   └── AI_HOST_DEPLOYMENT.md  # 权重目录与本地部署指南
├── 📁 mobile/       # React Native + Expo 移动端（Android + iOS）
│   └── ui-prototype/     # 独立 HTML UI 参考原型
├── 📁 communication/     # 扫描机端 DICOM 文件索引服务（可选）
├── 📁 docs/              # 项目文档
├── 📁 infrastructure/    # Docker Compose 文件、Nginx、MySQL 配置
├── 📁 dotenv/            # 环境变量模板（按服务域拆分）
├── 📄 manage_ai.sh       # AI 容器管理脚本
├── 📄 AGENTS.md          # 开发规则（移动端 + Web 前端）
└── 📄 README.md          # 本文档
```

## 🚀 本地开发快速启动

### 前置要求

| 工具 | 版本 | 用途 |
|---|---|---|
| Node.js | 18+ | 前端 |
| Python | 3.11 | 后端 |
| uv | 0.12+ | 后端依赖与工具管理 |
| Docker | 20.10+ | 基础设施服务 |

### 启动主系统

从 `dotenv/.env.*.example` 准备本地配置并替换占位符，已有部署保留数据库、MinIO、JWT 和应用账号凭据。对象存储需要独立的应用账号，配置见[对象存储与模型部署](docs/deployment/deploy_ai_service.md)。MinIO 构建及离线导入见[镜像说明](docs/deployment/build-troubleshooting.md#minio-镜像)。

```bash
./scripts/compose.sh build
./scripts/compose.sh up -d --wait
./scripts/compose.sh ps -a
```

`minio-init` 创建两个私有业务桶并授权应用账号。后端和 Worker 使用 `stellarmesh-objectstorage`，浏览器和移动端按预签名 URL 上传及下载。启动模型后可使用 AI 测量功能，正位和侧位模型统一使用 Python 3.12。

### 分别运行应用

- [后端本地开发](backend/README.md)
- [模型宿主机部署](model/AI_HOST_DEPLOYMENT.md)
- [独立容器和跨机部署](docs/deployment/deploy_ai_service.md)

前端单独开发时从仓库根目录运行以下命令。

```bash
npm install
npm run dev --workspace medical-imaging-frontend
```

### 访问地址

| 服务 | 地址 |
|---|---|
| 前端 | Compose 默认 http://localhost:3030，开发服务器 http://localhost:3000 |
| 后端 API | http://localhost:8080 |
| API 文档 | http://localhost:8080/api/v1/docs |
| MinIO 控制台 | http://localhost:9001 |

### 默认测试账号

| 角色 | 用户名 | 密码 |
|---|---|---|
| 系统管理员 | `admin` | `admin123` |
| 医生 | `doctor01` | `doctor123` |

## 🛠️ 技术栈

| 层 | 技术 |
|---|---|
| 前端 | Next.js 15.5 + React 19 + TypeScript + Tailwind CSS v4 |
| 后端 | Python 3.11 + FastAPI + SQLAlchemy 2.0 + Alembic + uv |
| 对象存储 | MinIO（Stellarmesh Python SDK）|
| AI 推理 | Python + YOLO（正面 :8001 / 侧面 :8002）|
| 数据库 | MySQL 8.0+ |
| 容器 | Docker + Docker Compose |
| 反向代理 | Nginx |

## 📚 文档

- [后端 README](backend/README.md)
- [前端 README](frontend/README.md)
- [AI 模型部署指南](model/AI_HOST_DEPLOYMENT.md)
- [项目文档](docs/README.md)
- [前端环境变量说明](frontend/docs/ENVIRONMENT_VARIABLES.md)
- [开发规则（AGENTS.md）](AGENTS.md)

## 🧪 测试

```bash
# 公共影像规则包与 Web 前端
npm run verify:core
npm run type-check:web
npm run lint:web
npm run test:web

# 后端
cd backend
uv sync --frozen
uv run pytest
uv run ruff check .
uv run ruff format --check .
uv run mypy
```

## 📊 核心功能

- ✅ **用户认证**: JWT + OAuth2 多角色权限管理
- ✅ **影像管理**: 上传至 MinIO 对象存储，通过短期签名 URL 访问
- ✅ **AI 自动测量**: 正面（Cobb 角/T1 倾斜）+ 侧面（SVA/PI/PT）
- ✅ **手动标注**: Fabric.js + Konva 画布，关键点拖拽调整
- ✅ **报告生成**: 可视化报告，指标汇总
- ✅ **数据统计**: 实时仪表板
- ✅ **移动端**: React Native + Expo（Android + iOS），[本地真机调试说明](mobile/README.md)

## ⚠️ 免责声明

本系统仅供学习和研究使用，不应直接用于临床诊断。任何医疗决策都应由合格的医疗专业人员做出。
