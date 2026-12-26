# Web 影像中心

[影像中心路由](../../../../frontend/app/imaging/page.tsx)组合搜索、列表和操作面板。[页面控制器](../../../../frontend/app/imaging/application/hooks/useImagingPageController.ts)负责认证、URL 筛选、分页、选择状态和功能装配。进入影像后由[查看器](image-viewer/viewer-architecture.md)处理测量、标注和报告。

## 模块边界

[features/](../../../../frontend/app/imaging/features/) 按用户操作拆分。组件通过属性接收数据和事件，业务 API 由 hooks 和用例通过 [imageServices](../../../../frontend/services/imageServices/) 调用。

| 模块 | 职责 |
| --- | --- |
| `search-filters`、`image-list` | 搜索、过滤、视图切换、分页和状态显示。查询条件由 `@xiehe/imaging-core/image-files` 构造 |
| `image-preview` | 预览地址、并发下载、失败重试和取消 |
| `image-actions` | 单张下载、编辑、重命名与删除 |
| `batch-operations`、`batch-export`、`batch-exam-type` | 批量选择、导出与修改检查类型 |
| `batch-import` | 浏览器文件预处理、上传与任务查询 |

## 缩略图

影像卡片通过批量地址接口请求 `thumbnail`，查看器、裁剪、下载和导出使用 `original`。[访问地址缓存](../../../../frontend/services/imageServices/imageFileAccessUrlService.ts)区分影像、原图版本和用途。清除一张影像的缓存时同时清除两类地址。

[预览队列](../../../../frontend/app/imaging/features/image-preview/hooks/useImagePreviewQueue.ts)按列表顺序下载，默认并发 4。遇到 `thumbnail_not_ready` 时按 1、2、4、8、16 秒重试。重试耗尽、生成失败或格式不支持时显示占位图，不自动下载原图。卡片用 `object-contain` 保留完整构图。生成与回填见[后端缩略图流水线](../../backend/image-thumbnails.md)。

## 批量导入

[导入面板](../../../../frontend/app/imaging/features/batch-import/)包含“新建导入”和“导入任务”。`useBatchImageImport` 管理选择、轮询、重试与列表刷新。虚拟列表按 `client_file_id` 关联任务，滚动不会重置进度。[共享用例](../../../../packages/xiehe-imaging-core/src/batch-import/application/run-batch-import.ts)负责分窗和并发，Web 适配器处理文件、图像转换及分片传输。

1. 选择文件、患者、检查类型、团队和是否翻转。从[批次接口](../../backend/image-batch-import/api.md)读取数量限制和会话窗口，获取失败时默认单批 200 个文件、每个窗口 10 个。
2. 需要翻转的图片优先使用 Web Worker 和 OffscreenCanvas，失败时回退主线程。准备失败的单个文件标记失败，其余文件继续。
3. 创建批次，按窗口申请会话。按[上传配置](../../../../frontend/infrastructure/upload/config.ts)限制同时上传的文件数和每个文件的并发分片数，默认分别为 2 和 3。会话窗口大小与并发数相互独立。
4. 每个文件用 `session_id` 和各分片 ETag 单独完成，成功后才记录 `image_file_id`。上传阶段结束后刷新影像列表并切换至任务页，AI 处理进度由批次接口提供。

### 恢复与重试

- 本地 `File` 仅在当前导入流程中保留。上传时禁止关闭面板，刷新页面后无法恢复未传完的分片。已排队任务仍可在任务页查询。
- 分片失败调用 `upload-failed`。会话已进入完成阶段时，后端可能返回 409，保留状态供[上传对账](../../backend/image-upload-sessions.md#检查和修复过期会话)恢复。
- 批次每页 10 条，文件进度每页 20 条。有未结束批次时每 2 秒刷新。终态包括 `COMPLETED`、`PARTIAL_FAILED`、`FAILED`。
- 已上传文件的 Kafka 发布或 AI 执行失败时，可对符合条件的文件重新入队，无需重新上传。过期任务的版本校验与处理见[批量导入流水线](../../backend/image-batch-import/image-batch-import-pipeline.md)。
