# AI 测量与对象存储部署

单张测量入口是 `POST /api/v1/image-files/{file_id}/ai/predict`。后端完成可见性检查后选择正位或侧位模型，模型接收影像 ID 和本次测量的读取链接。批量任务在领取和每次重试时重新签名，Kafka 消息只携带任务和关联记录的标识，原图引用保存在数据库中。

## 对象存储配置

[存储配置模板](../../dotenv/.env.storage.example)中的应用账号供后端与两个 Worker 使用。`minio-init` 在 MinIO 健康后创建私有影像桶和头像桶、配置 `xiehe-objects` 策略并用应用账号检查两个桶。该策略允许列出业务桶、获取桶区域、读写对象、中止分片和删除对象。管理员凭据只交给 MinIO 和初始化任务。不要把应用凭据复制到模型机器、前端配置或镜像中。

| 配置 | 使用方 | 示例 |
| --- | --- | --- |
| `STORAGE_ENDPOINT` | API、Worker 和 CLI 的 S3 内网地址 | `http://minio:9000` |
| `MINIO_PUBLIC_ENDPOINT` | 浏览器及移动端实际访问的签名入口，配置在 `dotenv/.env.minio` | `https://imaging.example.com` |
| `STORAGE_AI_ENDPOINT` | 后端与 AI Worker 的模型签名入口，模型端按相同值校验来源 | `http://frontend:3000` |
| `IMAGE_FILE_BUCKET` | 原图和缩略图桶，后端、Worker、Nginx 和模型共用 | `medical-image-files` |
| `USER_AVATAR_BUCKET` | 头像桶，后端和 Nginx 共用 | `medical-user-avatars` |
| `STORAGE_ACCESS_KEY`、`STORAGE_SECRET_KEY` | 初始化任务和业务服务使用的独立账号及密钥 | 在 `dotenv/.env.storage` 设置 |

三种地址都使用 HTTP(S) 根地址，不带路径、查询参数或凭据。签名包含 Host 和端口，签发后不能替换域名。跨主机传输使用可信内网或 TLS，限制模型端口只允许业务主机访问。

## 启动主系统

1. 按 [MinIO 模板](../../dotenv/.env.minio.example)设置管理员凭据、区域和公开入口。已有部署保留项目名、`minio_data` 卷、桶名和凭据。
2. `deploy_pc.sh` 会补齐缺失的应用配置。手工部署时为 `STORAGE_ACCESS_KEY` 指定独立账号，用 `openssl rand -hex 20` 生成一次密钥，填入 `STORAGE_SECRET_KEY` 并将文件权限设为 `0600`。账号已存在时初始化只验证凭据，不覆盖密码。
3. 按下文选择单机或外接模型。手工部署时从仓库根目录执行以下命令。已有 MinIO 离线镜像时按[离线说明](build-troubleshooting.md#minio-镜像)跳过 MinIO 构建，仍需准备其余启用的镜像。

```bash
./scripts/compose.sh config --services
./scripts/compose.sh build
./scripts/compose.sh up -d --wait
./scripts/compose.sh ps -a
```

确认 `minio-init` 和 `kafka-init` 均以 0 退出。服务更新时先构建，再执行 `up`。如果只重建后端而没有重建前端，执行 `./scripts/compose.sh exec -T frontend nginx -s reload` 刷新上游地址。变更模型或签名入口前，先等待在途任务完成。已签发链接在到期前仍需原签名账号和域名。

## 单机部署

[运行时模板](../../dotenv/.env.runtime.example)和 `./deploy_pc.sh --skip-pull` 首次生成的配置默认启用 `ai`。已有部署会沿用原配置，检查以下四项。缺少 `COMPOSE_PROFILES` 时，Compose 不会自动启用模型。启动前先放好[正侧位权重](../../model/README.md#权重与推理约定)。

```dotenv
# dotenv/.env.runtime
COMPOSE_PROFILES=ai

# dotenv/.env.backend
AI_AP_MEASUREMENT_OBJECT_URL=http://ai-ap:8001/api/measurement
AI_LAT_MEASUREMENT_OBJECT_URL=http://ai-lat:8002/api/measurement

# dotenv/.env.storage
STORAGE_AI_ENDPOINT=http://frontend:3000
```

模型使用 CPU 镜像，和主系统共用 `medical_network`，不发布宿主机端口。后端无需等待模型就能提供其他业务服务。启动 AI Worker 时，Compose 会等待前端和已启用的本地模型就绪。模型容器只接收签名入口和影像桶名，每个容器的 Docker 日志按 `20m`、最多 5 个文件轮转并压缩。

更换权重后可以只更新对应模型。例如更新正位模型并从后端验证内网探针。

```bash
./scripts/compose.sh build ai-ap
./scripts/compose.sh up -d --wait ai-ap
./scripts/compose.sh exec -T backend curl -fsS http://ai-ap:8001/health
./scripts/compose.sh exec -T backend curl -fsS http://ai-lat:8002/health
./scripts/compose.sh logs --tail=50 ai-ap ai-lat ai-worker
```

## 独立部署或关闭本地模型

在主系统 `dotenv/.env.runtime` 设置 `COMPOSE_PROFILES=`，已启用[监控](monitoring.md)时保留 `COMPOSE_PROFILES=monitoring`。主系统仍运行 AI Worker。开发机不做测量时，同时将 `dotenv/.env.backend` 中的两个模型地址设为空。新环境也可执行 `COMPOSE_PROFILES= ./deploy_pc.sh --skip-pull` 生成这种配置。

以主系统为 `192.168.1.10`、两种模型部署在 `192.168.1.20` 为例。将以下内容分别写入对应文件。独立容器中的 `localhost` 指向容器自己。

```dotenv
# 主系统 dotenv/.env.backend
AI_AP_MEASUREMENT_OBJECT_URL=http://192.168.1.20:16000/api/measurement
AI_LAT_MEASUREMENT_OBJECT_URL=http://192.168.1.20:16001/api/measurement

# 主系统 dotenv/.env.storage 及模型端两份 .env.build 中的相同值
STORAGE_AI_ENDPOINT=http://192.168.1.10:3030
IMAGE_FILE_BUCKET=medical-image-files
```

模型端以 `model/ap/.env.build.example`、`model/lat/.env.build.example` 创建本地 `.env.build`，分别保留各自的镜像名、容器名和端口。两个脚本先构建再替换容器，最多等待 120 秒直至健康检查通过，超时或启动失败时需要手动处理回退。AP 的 `deploy_from_tar.sh` 同样要求镜像包含健康检查。

```bash
./model/ap/deploy.sh
./model/lat/deploy.sh
curl -fsS http://127.0.0.1:16000/health
curl -fsS http://127.0.0.1:16001/health
```

同机独立容器可以把两个 IP 都设为主机局域网 IP。宿主机进程的操作见[模型宿主机说明](../../model/README.md#宿主机启动)。修改端点或 IP 后重建相应容器，使 API、AI Worker 和两个模型的配置同时生效。

切换模式时使用 `./scripts/compose.sh up -d --wait` 应用新配置。确认外接模型可用后，执行 `./scripts/compose.sh --profile ai stop ai-ap ai-lat` 停止仍在运行的本地模型。避免批量清理孤立容器，同项目中可能还有 RustFS。

## 验收与排错

- 对照[模型测量接口](../../model/README.md#测量接口)检查签名来源、桶名和有效期。排查时不要复制或记录完整签名 URL。
- 从 Web 测试一次含中文名的多分片上传、头像上传、原图和缩略图下载。未签名的私有对象请求应被拒绝。分别测量正位和侧位，再提交一次批量导入，确认缩略图和 AI 结果回写。仅访问 `/health` 无法验证取图和推理。
- 初始化失败时先核对管理员凭据、应用凭据和桶名。后端访问 S3 超时时检查 `STORAGE_ENDPOINT` 及容器网络。若只有浏览器失败，检查 `MINIO_PUBLIC_ENDPOINT`、Nginx Host 透传、ETag 响应头与系统时钟。
- 启动失败先检查权重是否齐全、非空以及加载日志。AP 的 `pose_model` 和 `pose_corner_model` 都应为 `true`。如批量任务停滞，核对 [Kafka 消费组与任务状态](../architecture/backend/image-batch-import/image-batch-import-pipeline.md)。宿主机重启时 Kafka 可能晚于 Worker 就绪，订阅失败会让 AI Worker 退出，由 Docker 自动重启。
- 模型返回 400 时检查双方的协议、主机、端口和影像桶。422 通常需要核对请求字段和镜像版本。502 时检查模型能否访问取图入口，签名是否过期，代理是否改写路径。503 时核对模型调用地址及取图配置。单独部署的模型可用 `docker logs --tail 50 medical-ai-ap-api` 和 `docker logs --tail 50 medical-ai-lat-api` 检查启动状态。
