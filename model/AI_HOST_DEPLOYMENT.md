# 模型宿主机部署

正位和侧位共用 [Python 3.12 环境](README.md)。先准备以下权重。

- 正位使用 `model/ap/weights/pose.pt` 和 `model/ap/weights/pose_corner.pt`。
- 侧位使用 `model/lat/weights/corner_model.pt` 和 `model/lat/weights/cfh_model.pt`。

使用 uv 0.12.10，在仓库根目录设置从模型进程可达的主系统入口。以下示例假定主系统的 Nginx 位于 `192.168.1.10:3030`。后端和 AI Worker 的 `STORAGE_AI_ENDPOINT` 必须使用完全相同的地址。无需把对象存储凭据传给模型。

```bash
export STORAGE_AI_ENDPOINT=http://192.168.1.10:3030
export IMAGE_FILE_BUCKET=medical-image-files
uv sync --project model --locked --no-dev
./model/ap/start_host.sh
./model/lat/start_host.sh
curl -fsS http://localhost:8001/health
curl -fsS http://localhost:8002/health
```

两个启动脚本都支持 `--status`、`--logs` 和 `--stop`。变更地址后先停止旧进程，再使用新环境变量启动。LAT 前台运行可使用 `./model/lat/start_server.sh`。

在主系统 `dotenv/.env.backend` 中将 `AI_AP_MEASUREMENT_OBJECT_URL` 和 `AI_LAT_MEASUREMENT_OBJECT_URL` 分别指向模型主机的 `:8001/api/measurement` 和 `:8002/api/measurement`。重新创建后端及 AI Worker，再从 Web 发起两种测量。独立 Docker、跨机器部署和常见错误见[模型部署指南](../docs/deployment/deploy_ai_service.md)。
