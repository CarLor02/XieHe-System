# Docker 镜像构建排查

从仓库根目录单独构建前后端镜像。

```bash
./scripts/compose.sh build frontend backend
```

此命令不会重启服务或执行数据库迁移。

## `apk add` 报 `Unable to open log: Permission denied`

如果前端构建时 `apk` 无权写入 `/var/log/apk.log`，先核对基础镜像、默认用户和工具。错误的本地镜像标签可能让构建继承其他应用的用户和文件系统。检查标签时可运行以下命令。

```bash
docker image inspect node:22-alpine \
  --format 'digests={{json .RepoDigests}} user={{json .Config.User}} labels={{json .Config.Labels}}'
docker run --rm --entrypoint /bin/sh node:22-alpine \
  -c 'id; command -v node; command -v npm; command -v caddy'
docker buildx imagetools inspect docker.io/library/node:22-alpine
```

[前端 Dockerfile](../../frontend/Dockerfile) 固定官方多架构清单的 digest。更新 Node 基础镜像时先核对来源和 digest，验证 `node --version`、`npm --version` 和完整构建。不要将业务镜像标记为官方基础镜像名。

## MinIO 镜像

[同一个 Dockerfile](../../infrastructure/docker/minio/Dockerfile)打包 MinIO 2025-10-15 和 mc 2025-08-13。`minio` 和 `minio-init` 都使用本地镜像 `xiehe-minio:2025-10-15`，无需单独拉取 mc。

### 构建和检查

先确认当前对象数据有可恢复的备份，保留原有项目名、`minio_data` 卷和 `dotenv/.env.minio` 凭据。提前构建镜像不会重启现有服务。服务器无法直连 Go 官方模块代理时，可在 `dotenv/.env.runtime` 中设置 `BUILD_GOPROXY=https://goproxy.cn,direct`，也可使用团队的 Go 模块代理。

```bash
./scripts/compose.sh build minio
docker run --rm --network none --pull never xiehe-minio:2025-10-15 --version
docker run --rm --network none --pull never --entrypoint mc xiehe-minio:2025-10-15 --version
```

先按[对象存储配置](deploy_ai_service.md#对象存储配置)准备应用账号。在维护窗口暂停对象写入，再执行以下命令。

```bash
./scripts/compose.sh up -d --no-build --pull never minio-init
./scripts/compose.sh ps -a minio minio-init
./scripts/compose.sh logs --tail=30 minio-init
docker inspect -f '{{.Name}} {{.Image}}' medical_minio medical_minio_init
```

两个镜像 ID 应相同。MinIO 健康后，初始化任务会创建缺失的 `medical-image-files` 和 `medical-user-avatars` 桶，并将两者的匿名访问设为私有。初始化容器以状态码 0 退出即成功。确认应用账号已授权，后端能读取既有影像和头像后再恢复写入。初始化失败时先检查凭据和日志，修复后重跑启动命令，不要删除数据卷。

### 离线导入

可以在与服务器架构相同的联网机器构建一次，再把镜像和校验文件传到服务器。

```bash
./scripts/compose.sh build minio
docker image save xiehe-minio:2025-10-15 | gzip > xiehe-minio.tar.gz
sha256sum xiehe-minio.tar.gz > xiehe-minio.tar.gz.sha256
```

在服务器上校验并导入，使用实际文件名。导入后按上面的维护窗口步骤启动。全量部署脚本会执行构建，完全离线时应使用上述 `--no-build --pull never` 方式。

```bash
sha256sum -c xiehe-minio.tar.gz.sha256
docker image load -i xiehe-minio.tar.gz
```
