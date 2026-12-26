# Docker 镜像构建排查

构建命令：

```bash
./scripts/compose.sh build frontend backend
```

此命令只构建镜像；验证构建不需要启动服务、执行数据库迁移或删除缓存/卷。

## `apk add` 报 `Unable to open log: Permission denied`

2026-10-21 在前端 builder 阶段复现该错误，退出码为 99。宿主机的
`node:22-alpine` 标签实际指向带有其他项目 Compose/Caddy 标签的镜像：
默认用户为 `65532:65532`，包含 Caddy，缺少 `node` 和 `npm`。构建继承该用户后，
`apk` 无权写入 root 所有的 `/var/log/apk.log`。仅提升权限仍无法提供缺失的 Node 工具。

只读检查本地镜像：

```bash
docker image inspect node:22-alpine \
  --format 'digests={{json .RepoDigests}} user={{json .Config.User}} labels={{json .Config.Labels}}'
docker run --rm --entrypoint /bin/sh node:22-alpine \
  -c 'id; command -v node; command -v npm; command -v caddy'
docker buildx imagetools inspect docker.io/library/node:22-alpine
```

重新拉取官方镜像可修复本地标签，不影响已经运行的容器：

```bash
docker pull docker.io/library/node:22-alpine
./scripts/compose.sh build frontend backend
```

前端 Dockerfile 现固定经过核对的官方多架构清单 digest，构建不会再把同名的本地
业务产物当作 Node 基础镜像。升级时应从官方仓库核对并更新 digest，再验证
`node --version`、`npm --version` 和完整构建。不要把业务产物标记为官方基础镜像名。

本次已确认错误标签的内容和官方清单不同；未定位到最初覆盖该标签的操作记录，
不据此推断覆盖者或操作方式。

## MinIO 镜像

旧部署分别从 Quay 拉取服务端和客户端，两个仓库的可用性相互独立。上游社区仓库已归档，[最后一次服务端发布](https://github.com/minio/minio/releases/tag/RELEASE.2025-10-15T17-29-55Z)提供源码构建说明。本项目用[同一个 Dockerfile](../../infrastructure/docker/minio/Dockerfile)打包 MinIO 2025-10-15 和 mc 2025-08-13，两个容器都使用本地镜像 `xiehe-minio:2025-10-15`。不需要单独拉取 mc。

### 现有服务器升级

先确认当前对象数据有可恢复的备份，保留原有项目名、`minio_data` 卷和 `dotenv/.env.minio` 凭据。提前构建镜像不会重启现有服务。服务器无法直连 Go 官方模块代理时，可在 `dotenv/.env.runtime` 中设置 `BUILD_GOPROXY=https://goproxy.cn,direct`，也可使用团队的 Go 模块代理。

```bash
./scripts/compose.sh build minio
docker run --rm --network none --pull never xiehe-minio:2025-10-15 --version
docker run --rm --network none --pull never --entrypoint mc xiehe-minio:2025-10-15 --version
```

在维护窗口暂停对象写入，再执行以下命令。此处假定服务器已经有本项目的 `storage-service` 镜像。初次部署请先执行 `./scripts/compose.sh build`。

```bash
./scripts/compose.sh up -d --no-build --pull never storage-service
./scripts/compose.sh ps -a minio minio-init storage-service
./scripts/compose.sh logs --tail=30 minio-init
docker inspect -f '{{.Name}} {{.Image}}' medical_minio medical_minio_init
```

两个镜像 ID 应相同。MinIO 健康后，初始化任务会创建缺失的 `medical-image-files` 和 `medical-user-avatars` 桶，并将两者的匿名访问设为私有。初始化容器以状态码 0 退出即成功。确认网关健康且能读取既有影像和头像后再恢复写入。初始化失败时先检查凭据和日志，修复后重跑启动命令，不要删除数据卷。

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
