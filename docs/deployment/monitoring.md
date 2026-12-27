# 单机监控与告警

Uptime Kuma 与业务服务共用主系统 Compose 和 `medical_network`，没有服务间启动依赖。管理员、通知和监控记录写入独立的本地 SQLite 数据卷 `uptime_kuma_data`。业务主机或 Docker 整体停机时，Kuma 也会离线。建议在云厂商侧独立监控实例、数据盘空间和业务域名的 HTTPS 可用性，通知渠道也要能独立工作。

## 启用与访问

在服务器的 `dotenv/.env.runtime` 修改已有的 `COMPOSE_PROFILES`。本地模型与监控同时运行填 `ai,monitoring`，使用外接模型时填 `monitoring`。开发机默认只启用 `ai`。已有实例可单独启动监控，无需停止业务。

```bash
./scripts/compose.sh config --quiet
./scripts/compose.sh up -d --wait uptime-kuma
./scripts/compose.sh ps uptime-kuma
```

默认只发布到宿主机 `127.0.0.1:3001`，可在 `dotenv/.env.ports` 修改 `UPTIME_KUMA_PORT`。在自己的电脑上建立 SSH 隧道，将下例的服务器地址换成实际地址。

```bash
ssh -N -L 3001:127.0.0.1:3001 user@server
```

浏览器打开 [本地管理页](http://127.0.0.1:3001)，首次启动立即创建管理员并启用双重验证。更改宿主机端口时同步调整隧道目标端口。无需公开管理页、模型端口、Docker Socket 或存储凭据。

## 添加监控

首次启动需要在管理页添加监控项。HTTP 检查使用 GET，接受 200，超时 10 秒，失败后每 30 秒重试，共重试 2 次。关闭响应正文保存和持续故障重复通知。按实际启用的服务选择下表。

| 名称 | 地址 | 类型与成功条件 | 间隔 |
| --- | --- | --- | --- |
| 核心服务 | `http://frontend:3000/api/v1/health/readiness` | HTTP JSON 查询，`data.status` 等于 `ready` | 60 秒 |
| Web 登录页 | `http://frontend:3000/auth/login` | HTTP 关键词，包含 `协和医疗影像诊断系统` | 120 秒 |
| 状态 Redis | `http://backend:8080/api/v1/health/component/redis` | HTTP JSON 查询，`data.status` 等于 `healthy` | 60 秒 |
| MinIO | `http://minio:9000/minio/health/live` | HTTP | 60 秒 |
| 正位模型 | `http://ai-ap:8001/health` | HTTP | 120 秒 |
| 侧位模型 | `http://ai-lat:8002/health` | HTTP | 120 秒 |

前端 `/health` 由 Nginx 直接返回。核心服务检查经过 Nginx、FastAPI 并执行 MySQL 查询，适合作为云端外部拨测的路径。若业务仅允许内网访问，在可访问的独立网络中探测。Redis 故障时组件接口仍可能返回 200，须判断 JSON。模型检查覆盖权重加载，MinIO 检查覆盖服务存活。推理结果、上传下载和后台任务消费仍需通过业务检查与日志排查。

另可按[备份状态上报](online-backup.md#备份状态上报)创建 Push 监控并启用独立定时器。停用 Kuma 前也要停用该定时器。

## 飞书通知

在飞书告警群添加[自定义机器人](https://open.feishu.cn/document/client-docs/bot-v3/add-custom-bot?lang=zh-CN)。在 Kuma 的「设置 → 通知」中选择 Feishu，填写 Webhook，保存后给监控项绑定通知。固定出口 IP 可配置白名单。当前固定版本的[飞书适配器](https://github.com/louislam/uptime-kuma/blob/2.5.13/server/notification-providers/feishu.js)没有签名密钥配置，测试文本与正式卡片也不同。

先确认测试消息送达，再新建临时监控检查正常的就绪地址，将预期值改为不会匹配的值，收到故障通知后改回 `ready`，确认恢复通知并删除临时监控。不要在监控名称、请求或消息中加入患者资料、对象键、签名链接、业务令牌或原始日志。

## 维护和故障处理

- 发布前可设置维护时段。常规增量更新保留未变化的 Kuma。启用监控时，镜像拉取或健康检查失败可能使整次部署返回非零。先执行 `./scripts/compose.sh ps -a` 检查实际服务状态。
- 优先恢复业务时，使用本地模型可临时执行 `COMPOSE_PROFILES=ai ./scripts/docker_start_all.sh`，外接模型用 `COMPOSE_PROFILES= ./scripts/docker_start_all.sh`。不要清理孤立容器。排障后按启用步骤单独恢复监控。
- 升级前单独停止 Kuma，备份整个 `/app/data` 卷到受保护的异机位置，再更新[镜像版本](../../infrastructure/docker/compose/monitoring.yml)并启动。业务在线备份不包含这个卷。普通 `down` 会中断监控并保留卷，禁止在生产环境执行 `down -v`。
- 要停用监控，先执行 `./scripts/compose.sh --profile monitoring stop uptime-kuma`，再从 `COMPOSE_PROFILES` 移除 `monitoring`。仅修改配置不会停止已运行的容器。
