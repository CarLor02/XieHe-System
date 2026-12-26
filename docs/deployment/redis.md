# 状态 Redis

主系统使用一个 Redis 服务，Compose 服务名为 `redis`，容器名为 `medical_redis`。患者和团队的查询由 MySQL 仓储处理，Redis 负责认证状态和对象清理任务的分布式锁。

## 连接和持久化

首次部署时从 `dotenv/.env.redis.example` 创建 `dotenv/.env.redis`。保留已有部署的凭据和数据库编号。

| 配置 | 默认值 | 用途 |
| --- | --- | --- |
| `REDIS_STATE_URL` | `redis://redis:6379/0` | 后端容器连接地址 |
| `REDIS_TIMEOUT` | `5` | 连接和读写超时秒数 |
| `REDIS_STATE_POOL_SIZE` | `20` | 每个后端进程的连接池上限 |
| `REDIS_PORT_BIND` | `127.0.0.1:6380:6379` | `dotenv/.env.ports` 中的宿主机端口映射 |

在宿主机直接运行后端时，可设置 `REDIS_STATE_URL=redis://127.0.0.1:6380/0` 连接本机容器。

[Redis 配置](../../infrastructure/redis/redis.conf)使用 `redis_data` 卷存放 AOF 和 RDB，AOF 每秒同步一次。内存达到上限时，`noeviction` 会拒绝需要更多内存的写入。此时应检查内存使用和过期时间，必要时扩容。清空数据或启用 LRU 可能导致令牌撤销记录和任务锁提前丢失。

## 检查服务

在仓库根目录运行以下命令。

```bash
./scripts/compose.sh ps redis
./scripts/compose.sh exec -T redis redis-cli ping
./scripts/compose.sh exec -T redis redis-cli info memory
```

`GET /api/v1/health/component/redis` 返回状态实例的可用性。正常时 `data.status` 和 `data.details.state` 均为 `healthy`，连接失败时均为 `unhealthy`。

## 故障和恢复

- 后端通过 `app/shared/redis/` 管理连接、刷新令牌、访问令牌黑名单和 API Key。读取认证状态失败时，依赖该状态的请求返回 HTTP 503。后续请求会重试连接。
- 对象清理调度器通过租约选出执行任务的进程，只有持有者可以续租和释放。未取得租约的进程不会启动清理任务。
- MySQL 在线备份不包含 Redis 持久卷。恢复时单独核查撤销记录、API Key 和任务租约，参见[恢复操作手册](online-backup.md)。
