# RustFS 并行验证与切换

Compose 可按需启用独立的 `rustfs` 服务，镜像固定为 `rustfs/rustfs:1.0.0`。
当前业务使用 MinIO。只需要[并行验证](#配置与启动)时，完成样本对比即可。以下[切换工具](#切换前准备)供另行安排维护窗口时使用。

**启用 RustFS 不会切换业务。** [Nginx](../../frontend/nginx.conf) 的两个桶代理仍指向 `minio:9000`，[Compose](../../infrastructure/docker/compose/backend.yml) 的启动依赖仍包含 `minio-init`。切换前必须先准备并验证目标端应用账号、代理、启动依赖及回退配置。工具不管理账号、路由和服务启停。

普通 `./scripts/compose.sh up -d --build` 不加载 RustFS，也不要求
`dotenv/.env.rustfs`。暂不迁移时无需准备 RustFS 配置。

## 配置与启动

以下操作从已有部署的仓库根目录执行。

```bash
# 仅首次创建，保留已有 RustFS 凭据。
if [ ! -f dotenv/.env.rustfs ]; then
  (umask 077; cp dotenv/.env.rustfs.example dotenv/.env.rustfs)
fi
```

编辑 `dotenv/.env.rustfs`，将 `RUSTFS_SECRET_KEY` 占位符替换为独立随机密钥，
例如使用 `openssl rand -hex 32` 生成。该文件已由 `.gitignore` 排除。
仅显式使用 `--with-rustfs`（或 `XIEHE_COMPOSE_RUSTFS=1`）时加载此文件。
`deploy_pc.sh` 在生成配置时也会补建此文件，并保留已有文件。现有部署只需按本文
单独启动 RustFS，无需运行整套部署脚本。

默认端口如下，可在现有 `dotenv/.env.ports` 中追加同名变量覆盖，无需重置该文件。

```dotenv
RUSTFS_API_PORT_BIND=127.0.0.1:9100:9000
RUSTFS_CONSOLE_PORT_BIND=127.0.0.1:9101:9001
```

```bash
./scripts/compose.sh --with-rustfs config --quiet
./scripts/compose.sh --with-rustfs pull rustfs
./scripts/compose.sh --with-rustfs up -d --no-deps rustfs
./scripts/compose.sh --with-rustfs ps rustfs
curl --noproxy '*' --fail http://127.0.0.1:9100/health
```

只启动 `rustfs` 不会重建现有业务服务。`--with-rustfs up -d` 会将 RustFS 和其他
默认服务一起启动，`--security` 与 `--with-rustfs` 可以按任意顺序组合。
普通启动不会主动停止或删除已经运行的 RustFS 实例，也不会清理它的数据卷。

| 用途 | 地址或名称 |
| --- | --- |
| 宿主机上的 S3 客户端 | `http://127.0.0.1:9100` |
| 同一 Compose 网络中的 S3 客户端 | `http://rustfs:9000` |
| 宿主机控制台 | `http://127.0.0.1:9101` |
| 容器 | `medical_rustfs` |
| 数据卷 | `xiehe-system_rustfs_data`，挂载 `/data` |
| 日志卷 | `xiehe-system_rustfs_logs`，挂载 `/logs` |

卷名称以上述 Compose 默认项目名 `xiehe-system` 为准，自定义项目名时前缀相应变化。
新建命名卷继承镜像目录的 `10001:10001` 权限，不复用 `minio_data`。
普通容器重建会保留数据，不要对整个生产 Compose 执行 `down -v`。

从个人电脑访问服务器上的控制台，可以使用 SSH 转发。

```bash
ssh -N -L 9100:127.0.0.1:9100 -L 9101:127.0.0.1:9101 user@server
```

随后在个人电脑打开 `http://127.0.0.1:9101`，使用 `.env.rustfs` 中的凭据登录。

### 样本对比

先在 RustFS 创建测试 bucket，选择普通小图、通过分片上传的原图及 WebP 缩略图，
记录源对象的 bucket、key、大小、ETag、Content-Type 和自定义元数据，再进行复制。
复制后检查字节内容及元数据，并单独记录 ETag 是否相同。上传方式或分片大小变化可能
使 ETag 改变，即使文件字节完全一致。

样本验证期间保持应用、签名端点、Nginx 上游和数据库 ETag 不变，不运行缩略图回填。

## 切换前准备

[对象复制和元数据工具](../../scripts/storage/)使用后端的 `storage-migration` 依赖组。先核对[数据库版本](database.md)和[不可变对象与历史引用](../architecture/backend/immutable-object-storage.md)。数据库至少应具备 `0010_avatar_versions` 中的影像和头像历史表结构。确认两个源桶都禁止匿名下载，避免将公开策略复制到目标。

在仓库根目录执行，后续示例中的路径均为绝对路径，入口脚本也支持相对于调用目录的路径。

```bash
TASK_ROOT="$PWD"
MIGRATION_ENV="$TASK_ROOT/dotenv/.env.storage-migration"
RUN_DIR="$TASK_ROOT/tmp/storage-migration-$(date +%Y%m%d-%H%M%S)"
mkdir -p "$RUN_DIR"
if [ ! -f "$MIGRATION_ENV" ]; then
  (umask 077; cp dotenv/.env.storage-migration.example "$MIGRATION_ENV")
fi
cd backend
uv sync --frozen --group storage-migration
cd "$TASK_ROOT"
```

编辑配置中的 `MIGRATION_DATABASE_URL`，使用宿主机能够访问的 MySQL 地址。
源/目标 S3 凭据默认从 `.env.minio`、`.env.rustfs` 读取，可以在迁移配置中设置
独立凭据。配置文件中的密码不要放在命令行参数里。脚本打印的信息和 JSON 清单不含密码。

## 预复制与核验

```bash
./scripts/storage/migrate_objects.sh --env-file "$MIGRATION_ENV" copy \
  --output "$RUN_DIR/precopy.json"
```

省略 `--bucket` 会迁移源端所有 bucket 的当前对象，也可以多次指定
`--bucket medical-image-files --bucket medical-user-avatars`。
保留 bucket 名和 key，复制 Content-Type、缓存/下载头、自定义元数据、对象 tags、
bucket policy 和服务支持的 bucket CORS 配置。空 bucket 也会创建。

每个对象流式下载到临时文件并计算 SHA-256，目标端再次下载校验。已有相同内容和元数据
的对象会直接复用，不同对象默认拒绝覆盖。最终同步源端更新时，显式添加 `--overwrite`。
此选项只用于 RustFS 尚未接收业务写入的迁移阶段。脚本从不删除源对象或目标端多余对象。

源对象数量、key、大小、ETag、修改时间在整批操作前后必须保持一致，否则返回失败，
不发布新的有效清单。失败后可以重跑并复用成功复制的对象。每次成功运行使用新的清单路径，
旧清单不会被覆盖。清单保存两端 ETag、SHA-256、元数据和时间，文件权限为 `0600`。
目标上已复制的对象在源端被删除后不会自动删除，业务库引用才决定用户可见内容，目标多余
对象应在迁移完成后单独审核清理。

```bash
./scripts/storage/migrate_objects.sh --env-file "$MIGRATION_ENV" verify \
  --manifest "$RUN_DIR/precopy.json"
```

`verify` 会重新下载两端全部对象核对 SHA-256，拒绝清单之后新增或变化的源对象。
应用保存的历史版本各有独立键，会随桶一起复制。工具不迁移 S3 原生版本历史、IAM 用户/密钥、
生命周期配置、全局服务器设置或保留锁。源桶开启或曾暂停版本管理、对象带保留锁时会拒绝。

## 生成元数据计划

```bash
./scripts/storage/migrate_metadata.sh --env-file "$MIGRATION_ENV" plan \
  --manifest "$RUN_DIR/precopy.json" --output "$RUN_DIR/preplan.json"
```

`plan` 读取数据库，不写入数据库。它覆盖原图 `storage_etag`、派生对象的
`source_storage_etag/object_key/storage_etag` 以及头像 ETag。已完成上传会话的 ETag
保留为历史证据，不改成当前对象的 ETag。未物理清理的影像及头像历史对象必须存在，
并核对源 ETag 和可用的文件大小。计划只调整历史行的 ETag，回退时一并还原。
进行中的影像或头像上传会话、缩略图任务都会阻止计划生成，
需要先完成或取消。

READY 缩略图必须确实属于当前 MinIO 原图。符合当前渲染契约的缩略图在原图 ETag 改变时，
会先复制到 RustFS 的新版本化 key，然后将该新引用纳入计划。MinIO 和 RustFS 中原来的
缩略图对象都保留。旧渲染版本继续保留原 key 和查看行为，并在计划中列为
`legacy_thumbnail_ids`，不会将旧版本图像伪装为当前 `v2`。后续可以使用[缩略图回填](../architecture/backend/image-thumbnails.md#分批回填)
升级，回填属于恢复写入阶段。

缺失的活跃原图/READY 缩略图、数据库与 MinIO 的 ETag 或大小不一致都会导致失败。
已删除且已物理清理的对象引用保留为审计记录，不补造对象。所有错误需要核实后重跑，
不能通过修改清单绕过检查。

## 维护窗口内切换

先备份数据库，阻止新增用户写入，等待或取消在途分片上传，并排空现有缩略图任务，
随后暂停入口及后台写入进程，保持 MySQL、MinIO、RustFS 可访问。上传、内容替换、
删除、头像操作、缩略图生成和对象清理都必须暂停，后端进程内也有对象清理调度器，
不能只停止缩略图 worker，也不要先停 worker 再等待它完成排队任务。
脚本要求 `--writers-stopped` 表明操作员已完成这些准备，不自动操作 Compose。

预复制之后的计划不能直接当作最终计划。维护窗口内重新生成最终清单和计划。

```bash
./scripts/storage/migrate_objects.sh --env-file "$MIGRATION_ENV" copy --overwrite \
  --output "$RUN_DIR/final-objects.json"
./scripts/storage/migrate_metadata.sh --env-file "$MIGRATION_ENV" plan \
  --manifest "$RUN_DIR/final-objects.json" --output "$RUN_DIR/final-plan.json"
./scripts/storage/migrate_metadata.sh --env-file "$MIGRATION_ENV" apply \
  --plan "$RUN_DIR/final-plan.json" --writers-stopped
```

`apply` 在一个数据库事务内锁定并核对迁移相关记录，校验源/目标对象版本，然后仅更新计划
允许的存储字段。新增、删除或已变化的相关记录会导致整批拒绝，中途失败回滚整个事务。
标注、患者关联、描述等业务字段不会被覆盖，业务更新时间也保持不变。成功后重复执行
同一计划会返回 `already applied`，无需另建迁移状态表。

应用暂停期间同步切换后端、两个 Worker 的 `STORAGE_ENDPOINT` 和应用凭据，以及 Nginx 的两个桶代理上游。
核对[浏览器和模型签名入口](deploy_ai_service.md#对象存储配置)，确认备份也指向目标存储。
保持原外部域名、bucket 路径、Host 和签名查询参数。连接检查不等于用户完整验收。
先完成只读验收并刷新浏览器旧访问地址，再恢复用户和后台写入。

## 验收失败时回退

仅在写入仍暂停且 MinIO 源对象保持迁移时版本的阶段执行回退。

```bash
./scripts/storage/migrate_metadata.sh --env-file "$MIGRATION_ENV" rollback \
  --plan "$RUN_DIR/final-plan.json" --writers-stopped
```

脚本会检查数据库当前字段仍等于本次迁移后的值，确认 MinIO 原对象仍可用，再恢复迁移前的
存储字段及缩略图引用。已恢复时返回 `already rolled back`。它保留 RustFS 数据，不要求
故障中的 RustFS 仍可访问。然后在恢复入口前将后端、Worker、Nginx 和备份配置一起切回 MinIO，重新获取
访问地址。

回退只恢复这次迁移的存储字段，不能用它覆盖迁移后用户的有效修改。恢复写入后出现新记录、
对象替换、删除、缩略图回填等变化，回退会拒绝，需要另做反向同步和新的元数据对齐。
不要直接恢复旧整库备份来覆盖这段时间的其他业务更新，也不要执行生产 `down -v`。

## 参考

- [RustFS 1.0.0 发布](https://github.com/rustfs/rustfs/releases/tag/1.0.0)
- [官方容器部署说明](https://docs.rustfs.com/en/installation/container/docker)
- [1.0.0 镜像目录与用户定义](https://github.com/rustfs/rustfs/blob/1.0.0/Dockerfile)
