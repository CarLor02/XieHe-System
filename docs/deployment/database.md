# MySQL 与状态 Redis

主系统使用一个 MySQL 8.0 实例和一个 Redis 7 实例。患者和团队查询直接读取 MySQL。Redis 保存认证状态和对象清理任务的租约。命令均从仓库根目录执行。

## MySQL 与 Alembic

按[数据库模板](../../dotenv/.env.database.example)准备 `dotenv/.env.database`，按[端口模板](../../dotenv/.env.ports.example)配置 `dotenv/.env.ports`。已有部署保持原项目名、卷和凭据。

| 配置 | 用途 |
| --- | --- |
| `MYSQL_DATABASE`、`MYSQL_ROOT_PASSWORD` | MySQL 首次创建数据目录时使用。修改环境文件不会重设已有数据库的密码 |
| `DB_HOST`、`DB_PORT`、`DB_USER`、`DB_PASSWORD`、`DB_NAME` | 后端启动时的连接探测，容器内地址为 `mysql:3306` |
| `DATABASE_URL` | SQLAlchemy 与 Alembic 的连接地址，指向与探测相同的库。密码中的特殊字符要做 URL 编码 |
| `TEST_DATABASE_URL` | 仅指向独立测试库，测试会清理数据 |
| `MYSQL_PORT_BIND` | 模板绑定 `127.0.0.1:3306:3306`。宿主机开发使用映射端口 |

[MySQL 容器](../../infrastructure/docker/compose/mysql.yml)使用 `mysql_data` 和 `mysql_logs` 卷。[后端入口](../../infrastructure/docker/backend-entrypoint.sh)等待 MySQL 可连接，执行 `alembic upgrade head` 后启动 API。Worker 等待 API 健康。表和对象引用关系见[业务数据与持久化](../architecture/database/database-design.md)。

```bash
./scripts/compose.sh ps mysql backend
./scripts/compose.sh exec -T backend alembic current
./scripts/compose.sh exec -T backend alembic heads
```

核对实际版本与代码版本。若后端未启动，查看 `./scripts/compose.sh logs --tail=100 mysql backend`。先排查探测参数、连接地址和数据库权限，再检查失败的具体版本。数据库版本不明或结构不一致时，不要直接用 `stamp` 跳过变更，也不要清空数据卷重建。

在宿主机开发时，确认进程环境中的 `DATABASE_URL` 指向开发库，再手动升级。维护已有业务库前应先检查[备份与恢复点](online-backup.md)，避免结构变更与备份同时进行。

```bash
cd backend
uv run alembic current
uv run alembic upgrade head
uv run alembic current
```

## 状态 Redis

首次部署时从 [Redis 模板](../../dotenv/.env.redis.example) 创建 `dotenv/.env.redis`。保留已有部署的凭据和数据库编号。

| 配置 | 默认值 | 用途 |
| --- | --- | --- |
| `REDIS_STATE_URL` | `redis://redis:6379/0` | 后端容器连接地址 |
| `REDIS_TIMEOUT` | `5` | 连接和读写超时秒数 |
| `REDIS_STATE_POOL_SIZE` | `20` | 每个后端进程的连接池上限 |
| `REDIS_PORT_BIND` | `127.0.0.1:6380:6379` | `dotenv/.env.ports` 中的宿主机端口映射 |

在宿主机直接运行后端时，可设置 `REDIS_STATE_URL=redis://127.0.0.1:6380/0` 连接本机容器。

[Redis 配置](../../infrastructure/redis/redis.conf)使用 `redis_data` 卷存放 AOF 和 RDB，AOF 每秒同步一次。内存达到上限时，`noeviction` 会拒绝需要更多内存的写入。此时应检查内存使用和过期时间，必要时扩容。清空数据或启用 LRU 可能导致令牌撤销记录和任务锁提前丢失。

### 服务检查

```bash
./scripts/compose.sh ps redis
./scripts/compose.sh exec -T redis redis-cli ping
./scripts/compose.sh exec -T redis redis-cli info memory
```

`GET /api/v1/health/component/redis` 返回状态实例的可用性。正常时 `data.status` 和 `data.details.state` 均为 `healthy`，连接失败时均为 `unhealthy`。

### 故障和恢复

- 后端通过 `app/shared/redis/` 管理连接、刷新令牌、访问令牌黑名单和 API Key。读取认证状态失败时，依赖该状态的请求返回 HTTP 503。后续请求会重试连接。
- 对象清理调度器通过租约选出执行任务的进程，只有持有者可以续租和释放。未取得租约的进程不会启动清理任务。
- MySQL 在线备份不包含 Redis 持久卷。恢复时单独核查撤销记录、API Key 和任务租约，参见[恢复操作手册](online-backup.md)。
