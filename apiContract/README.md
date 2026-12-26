# HTTP API 与共享 SDK

[openapi.json](openapi.json) 由本仓库的 FastAPI 应用离线导出，包含实际注册的路径、方法、参数和响应模型。可以直接将它导入支持 OpenAPI 的工具。非生产环境启动[后端](../backend/README.md)后可访问 `/api/v1/docs` 和 `/api/v1/redoc`。生产环境关闭在线文档。

## 调用示例

以下请求假定开发后端位于 `http://127.0.0.1:8080`。普通业务查询和修改使用固定 POST 路径，资源 ID、分页及筛选条件放在 JSON 中。

1. 调用 `POST /api/v1/auth/login`，提交 `username`、`password` 和可选的 `remember_me`。原始响应的令牌位于 `data.tokens`。
2. 访问业务接口时携带 `Authorization: Bearer <access_token>`。例如在本机用测试账号的令牌请求第一页患者。

```bash
curl -fsS http://127.0.0.1:8080/api/v1/patients/list \
  -H "Authorization: Bearer $ACCESS_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"page":1,"page_size":20}'
```

3. [统一响应](../backend/app/core/system/response.py)的成功数据位于 `data`。分页结果包含 `items` 和 `pagination`，后者提供 `total`、`page`、`page_size` 和 `total_pages`。共享 SDK 自动解包，调用方直接读取 `result.items`。未返回业务数据时 `data` 可以为 `null`。
4. 出错时先看 HTTP 状态和业务错误码。排查服务端问题用响应头 `X-Request-ID` 关联[应用日志](../backend/README.md#应用日志)，不要在日志或工单中粘贴请求凭据、患者数据或签名地址。

## 影像与对象存储

| 操作 | 调用约定 |
| --- | --- |
| 单张上传 | `POST /api/v1/upload/sessions` 返回会话和分片地址。逐片 PUT 收集 ETag，再用 `POST /api/v1/upload/sessions/{session_id}/complete` 提交 `parts`。只有完成后才有正式影像 ID |
| 完成状态不明 | `GET /api/v1/upload/sessions/{session_id}` 查询状态。完成请求可按同一会话重试，见[幂等完成与恢复](../docs/architecture/backend/image-upload-sessions.md) |
| 批量导入 | 每个文件独立完成上传和 AI 排队，详见[批次接口示例](../docs/architecture/backend/image-batch-import/api.md) |
| 读取 | `GET /api/v1/image-files/{file_id}/download-url` 获取原图链接。批量访问用 `POST /api/v1/image-files/download-urls`，区分 `original` 与 `thumbnail`，分别处理 `items` 和 `errors` |
| 单张 AI 测量 | `POST /api/v1/image-files/{file_id}/ai/predict` 使用业务认证，成功时直接返回模型 JSON。共享 SDK 使用 `responseMode: 'raw'`，保留 401 刷新和 HTTP 错误处理。见[模型接口](../model/README.md#测量接口) |
| 保存标注 | `POST /api/v1/image-files/get` 读取当前版本。`POST /api/v1/image-files/annotation/save` 提交 `file_id`、`annotation` 和 `expected_version`。409 时保留草稿，由用户决定如何处理冲突 |
| 替换原图 | `PATCH /api/v1/image-files/{file_id}/content` 同时核对原图键和标注版本，见[内容替换与历史引用](../docs/architecture/backend/immutable-object-storage.md#原图写入) |
| 头像 | `GET /api/v1/auth/me` 和 `PUT /api/v1/auth/me` 返回个人资料。头像使用[独立上传会话](../docs/architecture/backend/immutable-object-storage.md#头像会话) |

签名 GET/PUT 直接指向对象存储入口。使用独立的无会话客户端，保留原始方法、URL、查询参数和字节内容，禁止附加业务 Bearer。分片上传成功后必须读取 ETag 并调用后端完成接口。

## 客户端分层与会话

- [业务 API 工厂](../packages/xiehe-api-sdk/src/api/)用 `@stellarmesh/sdk` 的 `HttpApi` 声明请求，类型来自 `@xiehe/api-contracts/generated`。[患者接口](../packages/xiehe-api-sdk/src/api/patientApi.ts)展示了查询、分页和修改请求。
- [传输适配](../packages/xiehe-api-client/src/infrastructure/stellarmesh.ts)连接 SDK、业务会话及字节传输端口。平台在装配时绑定服务器和当前会话，共享包不读取环境变量或平台存储。
- Web 的 401、定时和窗口恢复刷新共用同一会话内的刷新请求。Expo 使用有序的 SecureStore 读写。退出或切换账号后，迟到的刷新结果不能修改新会话。
- `POST /api/v1/auth/refresh` 接收 `refresh_token`。SDK 解包后从 `result.tokens` 保存新令牌，再重放一次原请求。刷新明确失效、无刷新凭据或重放仍为 401 时退出。业务 403 表示权限不足，网络或临时服务故障保留会话。服务端令牌状态见[状态 Redis](../docs/deployment/database.md#状态-redis)。

## 生成与检查

先在仓库根目录执行 `npm ci` 和 `(cd backend && uv sync --frozen)`。后端修改接口后，更新契约和[生成类型](../packages/xiehe-api-contracts/src/generated.ts)，一起提交。请勿手工修改这两份文件。

```bash
npm run api:update     # 离线导出后端 OpenAPI 并生成 TypeScript
npm run api:generate   # 仅根据已有 JSON 生成 TypeScript
npm run api:check      # 检查后端、JSON 和 TypeScript 是否一致
npm run verify:api     # 检查传输、协议和 SDK
```

[导出脚本](../backend/scripts/export_openapi.py)调用 `app.openapi()`，不启动应用生命周期，也无需连接业务服务。生成器参数见[根目录脚本](../package.json)。FastAPI 使用 `separate_input_output_schemas=False`，DTO 名称应是有效的 TypeScript 标识符。

`--default-non-nullable` 会让部分带默认值的输入在 TypeScript 中成为必填字段，调用端要补齐默认值。省略字段与显式 `null` 仍有不同语义。标注和模型数据等开放 JSON 需要领域层另行校验。
