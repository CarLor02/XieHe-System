# 异步影像缩略图流水线

## 职责边界

- Imaging domain 定义派生 variant、状态、格式支持和版本化 object key。
- Application 在影像内容事务内登记 PENDING，提交后发布 Kafka；发布失败不回滚原图。
- Infrastructure 负责 SQLAlchemy 状态持久化、Stellarmesh SDK 流式读写和 Pillow 转换。
- Interface 提供 HTTP variant API、ThumbnailWorker 进程和手动 backfill CLI。
- 对象生命周期任务默认只读扫描，保留策略见[不可变对象与历史引用](immutable-object-storage.md)。

上传、批量导入和内容替换共享 `ThumbnailSchedulingService`。重命名及检查类型修改不涉及
原图字节和 ETag，因此不触发缩略图。

## 处理流程

```mermaid
sequenceDiagram
    participant API as Backend API
    participant DB as MySQL
    participant K as Kafka
    participant W as ThumbnailWorker
    participant S as MinIO

    API->>DB: 保存原图元数据并 upsert PENDING
    API->>DB: commit
    API-->>K: image.thumbnail.generate.requested.v1
    W->>DB: 条件 claim 并设置 PROCESSING lease
    W->>S: stat + 流式下载原图
    W->>W: Pillow 首帧/EXIF/LANCZOS/WebP
    W->>S: 写入版本化缩略图 key
    W->>DB: 校验源对象键、ETag 与任务状态后写 READY
```

消息 key 为 `image_file_id`。领取和写回均先锁原图，再锁派生记录。成功和失败回写都
核对领取时的原图键、事件 ETag 和 PROCESSING 状态。即使新旧内容 ETag 相同，过期任务也
不能写回新原图。多个任务可能复用同一缩略图键，Worker 不再主动删除对象。

### 并发写入约束

派生记录登记必须使用 `(image_file_id, variant)` 唯一键上的原子 upsert。禁止改回
“对可能不存在的派生记录执行 `SELECT FOR UPDATE`，随后再 `INSERT`”的写法：MySQL InnoDB
在 `REPEATABLE READ` 下会为缺失记录获取 gap lock，并发完成不同影像上传时也可能在唯一
索引末端形成死锁。

基础设施只把 MySQL `1205` 和 `1213` 翻译为可重试持久化错误。应用层最多重试三次完整
数据库阶段，并使用指数退避。multipart 完成、批量导入对象确认和内容替换等外部存储操作
必须在重试阶段之外执行一次，避免数据库锁竞争导致外部副作用被重复提交。

## 图像约束

- 支持 PNG、JPEG、TIFF，TIFF 只取首帧；DICOM 和 OTHER 不调度。
- Worker 使用应用账号，通过 SDK 将原图流式写入临时文件。
- Pillow 转换在线程池执行，应用 EXIF 方向，最长限制为 `640x960`。
- 使用 LANCZOS 保持比例缩放，不裁剪；输出 WebP quality 80。
- 8 位灰度保持 `L`；无符号 16 位灰度必须先把 `0~65535` 线性映射到
  `0~255`，禁止直接转 RGB 导致高位像素饱和为白色。
- 无法从格式和 Pillow mode 确定显示范围的整数或浮点影像应明确失败，不使用隐式
  min-max 或 autocontrast 改变医学影像灰度关系。
- 无法解码、像素炸弹和不支持格式是永久失败；存储/网络异常按指数退避，最多五次。

## 渲染版本

缩略图对象 key 同时包含渲染契约版本和原图 ETag 摘要：

`{file_uuid}/derivatives/card-thumbnail/{render_version}/{source_etag_hash}.webp`

原图字节不变但缩略图显示算法变化时，必须递增渲染版本。READY 有效性同时比较原图
ETag 和当前渲染版本。旧版本由 backfill 重新入队，无引用的旧对象交由只读对账识别。
禁止覆盖旧版本的同一个对象 key，否则浏览器、预签名 URL 或对象缓存可能继续返回旧内容。

## 恢复机制

Worker 内只有一个恢复扫描循环，周期处理：

- 超时仍为 PENDING 的任务；
- lease 已过期的 PROCESSING 任务；
- 到达 `next_retry_at` 的 FAILED 任务。

历史上没有派生记录的影像不会被运行时扫描器无界发现，而由显式 backfill CLI 处理。
渲染版本落后的 READY 记录也由同一个 CLI 分批处理。这避免部署后突然对全部历史对象
产生负载。

## 分批回填

恢复数据或升级渲染版本后，在仓库根目录先预览待处理数量。确认 Kafka 和 `thumbnail-worker` 正常，再执行第二条命令。

```bash
./scripts/compose.sh exec -T -e DEBUG=false backend python -m app.contexts.imaging.interface.cli.backfill_thumbnails --dry-run --batch-size 100
./scripts/compose.sh exec -T -e DEBUG=false backend python -m app.contexts.imaging.interface.cli.backfill_thumbnails --batch-size 100
```

`--batch-size` 控制分页大小，默认扫描全部候选。可用 `--from-id` 指定起始影像 ID（含），用 `--limit` 限制扫描总数。预览中的 `queued` 表示候选数，包含 READY 但渲染版本落后的记录，预览本身不会入队。命令跳过当前原图和渲染版本已有的 READY 记录。发布失败时返回非零退出码，已提交的 PENDING 记录可由 Worker 恢复。

```sql
SELECT status, COUNT(*) FROM image_file_derivatives
WHERE variant = 'CARD_THUMBNAIL' GROUP BY status;

SELECT id, image_file_id, retry_count, last_error, next_retry_at
FROM image_file_derivatives WHERE status = 'FAILED'
ORDER BY updated_at DESC LIMIT 100;
```
