# Web 前端

[Next.js 与 React 应用](package.json)提供患者管理、影像上传、测量、标注和报告功能。Web 与 Expo 共用 [API 契约和 SDK](../apiContract/README.md)、[业务规则](../docs/architecture/frontend/shared-business-core.md)和[影像规则](../docs/architecture/frontend/imaging/image-viewer/shared-imaging-core.md)。

## 本地开发

使用 Node.js 22.13+、npm 10.9+。启动[后端](../backend/README.md)，在 `frontend/.env.local` 中配置浏览器可达的后端根地址。下面假定后端映射到本机 8080 端口。

```dotenv
NEXT_PUBLIC_API_URL=http://127.0.0.1:8080
```

[HTTP 客户端](infrastructure/http/config.ts)读取 `NEXT_PUBLIC_API_URL`。业务 API 路径自带 `/api/v1`，根地址不要重复拼接该前缀。若留空，浏览器使用同源路径，需要反向代理。修改配置后重启开发服务器。

从仓库根目录安装 workspace 依赖并启动开发服务，访问 `http://localhost:3000`。

```bash
npm ci
npm run dev --workspace medical-imaging-frontend
```

## 代码入口

- [app/](app/) 按路由组织页面。页面组合功能模块，业务状态、网络请求和纯规则分别由 hooks、用例和领域模块负责，见[开发约定](../AGENTS.md)。
- [影像中心](../docs/architecture/frontend/imaging/imaging-architecture.md)包含筛选、预览、批量导入和影像操作。[查看器](../docs/architecture/frontend/imaging/image-viewer/viewer-architecture.md)负责标注、测量、关键点与报告交互。
- [services/](services/) 提供面向页面的业务操作。[infrastructure/](infrastructure/) 负责 HTTP、上传配置和平台适配。跨应用的请求声明位于[共享 SDK](../packages/xiehe-api-sdk/src/api/)。

## 检查与构建

```bash
npm run type-check:web
npm run lint:web
npm run test:web
npm run build:web
```

[生产镜像](Dockerfile)将静态导出交给 [Nginx](nginx.conf) 提供服务，容器监听 3000，主系统通常映射为 3030。`NEXT_PUBLIC_*` 会在构建时写入客户端，勿放入密钥。修改 [Compose 前端配置](../dotenv/.env.frontend.example)后重新构建。

```bash
./scripts/compose.sh build frontend
./scripts/compose.sh up -d frontend
```

## 请求排查

- 页面请求失败时，先在浏览器网络面板确认实际请求地址，再检查后端的 `/health` 与跨域配置。
- 影像上传、下载或头像失败时，分别检查业务接口和签名链接。浏览器必须能访问 `MINIO_PUBLIC_ENDPOINT`，分片 PUT 成功后必须能读取 ETag。
- AI 按钮调用 `POST /api/v1/image-files/{file_id}/ai/predict`。模型地址和签名入口由后端与模型配置，见[存储和模型排错](../docs/deployment/deploy_ai_service.md#验收与排错)。
