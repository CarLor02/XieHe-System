# AI 测量与对象存储部署

Web、移动端和批量任务继续使用现有后端接口。单张测量入口是 `POST /api/v1/image-files/{file_id}/ai/predict`。后端完成可见性检查后选择正位或侧位模型，模型只接收本次影像的读取链接。批量任务在领取和每次重试时重新签名，数据库和 Kafka 保留对象引用。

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

## 首次部署和已有部署升级

1. 保留现有 `dotenv/.env.minio` 中的管理员凭据、区域和公开入口。保留原有项目名、`minio_data` 卷、两个业务桶名及数据库中的对象键。无需搬迁文件或修改数据库。
2. 使用 `deploy_pc.sh` 时，脚本会给已有 `dotenv/.env.storage` 补充缺失的应用配置。手工部署时为 `STORAGE_ACCESS_KEY` 指定独立账号，用 `openssl rand -hex 20` 生成一次密钥，填入 `STORAGE_SECRET_KEY` 并将文件权限设为 `0600`。不要重复生成密钥。用户已存在时初始化只验证凭据，不覆盖密码。使用自建桶名时同步配置 Nginx 和模型。
3. 根据以下部署方式设置模型地址。后端、两个 Worker、Nginx 和模型需要协调发布。先构建镜像，暂停新测量、上传和批量导入，等在途任务完成，再切换。旧部署尚未过期的浏览器签名依赖原签名账号和域名，在有效期内保留它们。
4. 从仓库根目录启动。已有 MinIO 镜像的离线机器可按[构建与离线说明](build-troubleshooting.md#minio-镜像)跳过 MinIO 构建。

```bash
./scripts/compose.sh build minio backend frontend
./scripts/compose.sh up -d minio-init
./scripts/compose.sh ps -a minio minio-init
./scripts/compose.sh logs --tail=30 minio-init
./scripts/compose.sh up -d --wait
```

确认初始化任务退出码为 0，完成下面的测量及上传验收后，仅移除本项目已经退役的旧网关容器。不要全局清理孤立容器，同一项目可能还有单独启动的 AI 服务和 RustFS。回退时恢复配套镜像和配置，保留数据卷。

## 方式一：主系统与模型共用 Compose 网络

从已检出的代码部署时运行 `./deploy_pc.sh --skip-pull --with-ai`。脚本默认按局域网 IP 生成模型调用地址和签名入口。若全部容器都在 `medical_network` 中，也可以在 `dotenv/.env.backend` 使用下列容器地址，并在 `dotenv/.env.storage` 配置 `STORAGE_AI_ENDPOINT=http://frontend:3000`。

```dotenv
AI_AP_MEASUREMENT_OBJECT_URL=http://ai-ap:8001/api/measurement
AI_LAT_MEASUREMENT_OBJECT_URL=http://ai-lat:8002/api/measurement
```

`dotenv/.env.ai` 只需配置 `AI_AP_PORT_BIND` 和 `AI_LAT_PORT_BIND`。Compose 仅向模型传递签名入口和影像桶名。模型镜像使用仓库锁定的 Python 3.12 和 CPU 运行时。

## 方式二：独立容器或跨机器部署

以主系统为 `192.168.1.10`、两种模型部署在 `192.168.1.20` 为例。将以下内容分别写入对应文件。独立容器中的 `localhost` 指向容器自己。

```dotenv
# 主系统 dotenv/.env.backend
AI_AP_MEASUREMENT_OBJECT_URL=http://192.168.1.20:16000/api/measurement
AI_LAT_MEASUREMENT_OBJECT_URL=http://192.168.1.20:16001/api/measurement

# 主系统 dotenv/.env.storage 及模型端两份 .env.build 中的相同值
STORAGE_AI_ENDPOINT=http://192.168.1.10:3030
IMAGE_FILE_BUCKET=medical-image-files
```

模型端以 `model/ap/.env.build.example`、`model/lat/.env.build.example` 创建本地 `.env.build`，分别保留各自的镜像名、容器名和端口。已有镜像部署也要更新这两份文件并重新创建容器。模型无需接收整份后端配置。

```bash
./model/ap/deploy.sh
./model/lat/deploy.sh
curl -fsS http://127.0.0.1:16000/health
curl -fsS http://127.0.0.1:16001/health
```

同机独立容器可以把两个 IP 都设为主机局域网 IP。宿主机进程的操作见[模型宿主机说明](../../model/AI_HOST_DEPLOYMENT.md)。修改端点或 IP 后重建相应容器，使 API、AI Worker 和两个模型的配置同时生效。

## 验收与排错

- 两个模型都使用 `POST /api/measurement`，请求包含 `image_id` 和 `image_url`。签名 URL 只允许指定来源、影像桶和一次 GET 操作，有效期 120 秒。有效期内可以重复读取，勿写入日志、聊天或任务表。模型拒绝跟随跳转。
- 从 Web 测试一次含中文名的多分片上传、头像上传、原图和缩略图下载。未签名的私有对象请求应被拒绝。分别测量正位和侧位，再提交一次批量导入，确认缩略图和 AI 结果回写。仅访问 `/health` 无法验证取图和推理。
- 初始化失败时先核对管理员凭据、应用凭据和桶名。后端访问 S3 超时时检查 `STORAGE_ENDPOINT` 及容器网络。若只有浏览器失败，检查 `MINIO_PUBLIC_ENDPOINT`、Nginx Host 透传、ETag 响应头与系统时钟。
- 模型返回 400 时检查双方的协议、主机、端口和影像桶。422 通常需要核对请求字段和镜像版本。502 时检查模型能否访问取图入口，签名是否过期，代理是否改写路径。503 时核对模型调用地址及取图配置。单独部署的模型可用 `docker logs --tail 50 medical-ai-ap-api` 和 `docker logs --tail 50 medical-ai-lat-api` 检查启动状态。
