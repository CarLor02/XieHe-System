# 在线备份服务器操作手册

适用于单机 Docker 部署的 MySQL 8.0 和 S3 兼容存储。按[设计说明](../architecture/backend/online-backup.md)，备份期间可以继续提供业务服务。默认备份根目录固定为 `/srv/xiehe-system/backups/`，密钥和运维配置放在 `/etc/xiehe-online/`。本文命令均以 root 在服务器上的项目根目录执行。**不要在聊天、工单、公共终端记录中粘贴真实密码、对象键或解码后的日志。**

| 需求 | 入口 |
| --- | --- |
| 首次部署 | [准备环境](#准备环境) → [配置账号](#配置账号) → [建立基线并安装](#建立基线并安装) |
| 例行操作 | [接入备份告警](#备份状态上报) · [日常检查](#日常检查) · [排查失败](#排查失败) |
| 误删记录、错误 SQL | [选择恢复点](#选择恢复点) · [检查和提取数据库记录](#检查和提取数据库记录) |
| 找回影像、头像、配置 | [提取单个对象或配置](#提取单个对象或配置) |
| 数据卷损毁和恢复演练 | [联合恢复到独立环境](#联合恢复到独立环境) · [切换与清场](#切换与清场) |

## 准备环境

1. 合并并拉取代码。确认应用已完成 `0010_avatar_versions` 或兼容的后续迁移。保留之前的可用备份和密码。暂时保持 `dotenv/.env.storage` 中 `OBJECT_CLEANUP_DRY_RUN=true` 和 `OBJECT_RETENTION_DAYS=45`，确认没有旧进程或桶生命周期规则提前清理必要对象。
2. 项目目录需长期存在、由可信管理员维护，路径只使用英文、数字、下划线、点、斜线和连字符。建议项目与备份目录分开，例如项目位于 `/opt/XieHe-System`。若项目本身在 `/srv/xiehe-system`，检查 backups 中有无旧的 deploy_* 目录。先单独保存已有目录，禁止清空备份目录或对其运行 git clean、rsync --delete。新版 deploy.sh 将部署前的明文配置副本放在项目的 .deployment-backups 目录，已有文件不迁移。
3. 备份优先用独立挂载盘。先挂载，再创建或检查目录。既要为两桶现有数据和后续增量、35 天数据库和日志留空间，也要为未压缩 SQL、解密回放日志、临时文件和 Docker 沙箱卷留空间。2 GiB 默认阈值只是开始前的最低检查，不代表容量足够。
4. 工具依赖 Docker、systemd、Git、uv、Python 3.11、age、age-keygen、zstd、MySQL 官方 8.0 的 mysqlbinlog。脚本使用项目 uv.lock，已有 boto3 依赖，无需 rclone。预先拉取和生产 MySQL 匹配的沙箱镜像。工具不会改变生产 MySQL 配置。

```bash
umask 077
install -d -m 0700 /etc/xiehe-online /srv/xiehe-system/backups
findmnt -T /srv/xiehe-system/backups
df -h /srv/xiehe-system/backups "$(docker info -f '{{.DockerRootDir}}')"
df -i /srv/xiehe-system/backups
docker ps --format '{{.Names}}  {{.Image}}'
docker image inspect mysql:8.0 --format '{{.Id}}'
command -v uv git docker age age-keygen zstd mysqlbinlog
mysqlbinlog --no-defaults --version
uv python install 3.11
(cd backend && uv sync --frozen)
./scripts/backup/backup.sh --help
```

若系统使用 APT，可以从发行版仓库安装 age 和 zstd。项目的 mysql:8.0 镜像可能没有 mysqlbinlog。宿主机需准备官方 8.0 工具，版本输出应含 `Ver 8.0.`，不要用同名的 MariaDB 工具代替。已配置匹配系统和架构的 [MySQL 官方 APT 仓库](https://dev.mysql.com/doc/mysql-apt-repo-quick-guide/en/) 时，可按以下方式仅提取二进制，避免安装或启动第二个数据库服务。若已有合适版本则跳过。

```bash
(
  set -eu
  work=$(mktemp -d)
  cd "$work"
  apt-get download 'mysql-community-server-core=8.0.*'
  dpkg-deb -x mysql-community-server-core_8.0*.deb package
  ./package/usr/bin/mysqlbinlog --no-defaults --version
  install -m 0755 package/usr/bin/mysqlbinlog /usr/local/bin/mysqlbinlog
  echo "确认工具可用后清理下载目录 $work"
)
```

如缺少动态库，按本机包管理器检查对应依赖。升级 MySQL 时同步复核工具版本。先核对源库，不在运行中直接更改日志格式或清除日志。

```bash
docker exec -it medical_mysql mysql -uroot -p
```

```sql
SELECT VERSION(), @@server_uuid, @@log_bin, @@log_bin_basename,
       @@binlog_format, @@binlog_row_image, @@gtid_mode, @@sync_binlog,
       @@binlog_encryption, @@binlog_expire_logs_seconds;
SHOW MASTER STATUS;
SHOW BINARY LOGS;
USE medical_imaging_system;
SELECT * FROM alembic_version;
SELECT engine, COUNT(*) FROM information_schema.tables
 WHERE table_schema=DATABASE() AND table_type='BASE TABLE' GROUP BY engine;
```

要求 MySQL 8.0.26 及以上的 8.0 版本、InnoDB、log_bin=1、ROW、FULL、GTID OFF、sync_binlog=1、binlog_encryption=0、无日志过滤。路径应在容器 /var/lib/mysql 目录下。源日志建议至少保留 7～14 天，已有 30 天可沿用。单独归档保留更长的恢复链。正式部署前确认主机和 MySQL 时钟同步，使用 `timedatectl` 检查本地时区。

## 配置账号

### MySQL

使用容器内本地连接的独立账号。下例适用于默认数据库。自定义库名须同时修改授权和后续配置。建议在受控终端用随机密码，下面的占位符不能直接用。若账号已存在，先检查授权。

```sql
CREATE USER 'xiehe_backup'@'localhost' IDENTIFIED BY '<替换成独立随机密码>';
GRANT RELOAD, REPLICATION CLIENT, SHOW_ROUTINE ON *.* TO 'xiehe_backup'@'localhost';
GRANT SELECT, SHOW VIEW, TRIGGER, EVENT ON medical_imaging_system.*
  TO 'xiehe_backup'@'localhost';
SHOW GRANTS FOR 'xiehe_backup'@'localhost';
```

RELOAD 用于获取快照坐标和轮转日志，REPLICATION CLIENT 用于查询日志。触发器、事件相关权限具有额外能力，请限制为本地连接。原始日志通过宿主机 Docker 管理权限读取，仅限可信运维人员执行。

### 对象存储

核对当前业务实际连接的 S3 端点。不要将仅供迁移测试的 RustFS 实例当成生产源。默认 MinIO 宿主机地址为 `http://127.0.0.1:9000`，按 `dotenv/.env.ports` 核实。给备份任务新建独立只读密钥。在支持 IAM 策略的管理界面或 mc 中创建并授予如下权限，自定义桶需同步修改资源名。

```json
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Effect": "Allow",
      "Action": ["s3:ListBucket"],
      "Resource": ["arn:aws:s3:::medical-image-files", "arn:aws:s3:::medical-user-avatars"]
    },
    {
      "Effect": "Allow",
      "Action": ["s3:GetObject", "s3:GetObjectTagging"],
      "Resource": ["arn:aws:s3:::medical-image-files/*", "arn:aws:s3:::medical-user-avatars/*"]
    }
  ]
}
```

### 本机密钥和配置

首次创建 age 密钥。已存在时严禁重新生成覆盖。保管一份与服务器分开的私钥副本，例如受控的离线密码库，同时保存备份工具配置。**私钥丢失后无法解密已备份的数据。** 定时验证需要读取本机私钥，请限制 root、Docker 和仓库写权限。

```bash
umask 077
test -e /etc/xiehe-online/identity.txt || age-keygen -o /etc/xiehe-online/identity.txt
test -e /etc/xiehe-online/backup.env || install -m 0600 \
  scripts/backup/backup.env.example /etc/xiehe-online/backup.env
chmod 0600 /etc/xiehe-online/{identity.txt,backup.env}
vi /etc/xiehe-online/backup.env
```

按[配置模板](../../scripts/backup/backup.env.example)填入 MYSQL_PASSWORD、S3_ACCESS_KEY、S3_SECRET_KEY，核对库名、桶、端口、保留期、镜像和空间阈值。配置使用 dotenv 语法，不展开变量，建议使用单引号。不要把私钥或备份配置放进项目。若需换用不同配置，参数放在子命令之前，例如 `./scripts/backup/backup.sh --env-file /root/recovery.env status`。

## 建立基线并安装

避开数据库迁移、对象存储切换、长事务和磁盘高负载时段。无需停应用。下文的 `B` 在每次新终端里重新设置。

```bash
B=./scripts/backup/backup.sh
"$B" init
"$B" check
"$B" run
"$B" list
"$B" verify --deep
"$B" status
```

逐条确认退出码为 0。首次 run 会复制两个桶、建立全量基线并启动一次性 MySQL 容器。输出需显示联合快照已验证。若过期缺失数量大于 0，先核对是否确属旧的软删除记录。首次执行较久时，在安装前依次补跑 `"$B" archive`、`"$B" copy` 和 `"$B" status`。建议先完成一次下文的联合恢复演练。

```bash
# 可选，先预览实际生成的单元
preview=$(mktemp -d)
./scripts/backup/install.sh --render "$preview"
systemd-analyze verify "$preview"/*.service "$preview"/*.timer

# 正式写入 /etc/systemd/system 并启用定时器
./scripts/backup/install.sh
systemctl list-timers --all 'xiehe-online-*'
```

安装程序会再次执行 check 和 status，默认启用以下四个定时器。任务按服务器本地时间运行，关机期间错过的任务开机后补一次。共用文件锁，同一时间只运行一个任务，手动命令也可能等锁。

| 定时器后缀 | 计划 | 对应命令 |
| --- | --- | --- |
| full | 每日 02:00 | run |
| binlog | 每小时 10 分 | archive |
| objects | 每小时 20 分 | copy |
| verify | 每周日 04:30 | verify --deep |

代码和工具目录变更后重新执行安装脚本。若需暂时停用定时器，执行下列命令。已开始的服务会继续运行，待其结束再切换代码。恢复调度可重新运行安装脚本，按需单独恢复状态上报。

```bash
systemctl disable --now xiehe-online-{full,binlog,objects,verify,status}.timer
systemctl list-units 'xiehe-online-*.service'
```

## 备份状态上报

已部署[本机 Uptime Kuma](monitoring.md)时可启用。安装脚本生成第五个定时器 `xiehe-online-status.timer`，默认不启用。旧部署升级后先重新执行 `./scripts/backup/install.sh`，再按以下步骤配置。

1. 在 Kuma 中新建 Push 监控，名称可用「生产环境 · 备份状态」。心跳间隔建议 **8100 秒**，重试次数 **0**。每小时 40 分检查一次，明确失败立即标为故障，超过 2 小时 15 分未收到心跳也会告警。这个间隔允许偶尔因长备份或维护错过一轮检查。
2. 用编辑器在 `/etc/xiehe-online/backup.env` 中添加 `KUMA_PUSH_URL`，值为管理页生成的完整 Push URL，用单引号包裹。保持文件权限 `0600`。只接受 `http://127.0.0.1:3001/api/push/<令牌>` 或 localhost 同等地址，端口按服务器的 `UPTIME_KUMA_PORT` 调整。不要将令牌放入命令行、项目 dotenv、单元文件或日志。
3. 手工验证成功且 Kuma 已收到心跳后，单独启用定时器。

```bash
./scripts/backup/backup.sh status --push
systemctl enable --now xiehe-online-status.timer
systemctl list-timers --all xiehe-online-status.timer
journalctl -u xiehe-online-status.service -n 20 --no-pager
```

状态检查沿用下文的本地校验，释放备份锁后只发送 `up/backup_ok` 或 `down/backup_failed`，忽略示例 URL 中原有的查询参数。检查失败或 Kuma 未确认接收均返回非零。检查任务最多运行 50 分钟，等锁超时、无法读取配置或上报失败时，由 Kuma 的心跳超时兜底。Kuma 自身停机期间无法通知。

普通 `status` 和原有备份命令均不发通知。故障详情留在本机，可单独执行 `status` 区分备份与上报故障。停用监控前运行 `systemctl disable --now xiehe-online-status.timer`，并在 Kuma 中暂停该监控项。

## 日常检查

未启用上报时建议每天检查状态。每周确认深度验证结果，每月做一次隔离恢复并记录耗时。

```bash
B=./scripts/backup/backup.sh
"$B" status
"$B" list
systemctl list-timers --all 'xiehe-online-*'
journalctl -u 'xiehe-online-*.service' --since yesterday --no-pager -n 100
df -h /srv/xiehe-system/backups
df -i /srv/xiehe-system/backups
```

- status 返回非零表示需要检查。它核对磁盘阈值、快照文件和成功标记、日志序列与长度、上次任务结果，以及全量 26 小时、对象和日志 2 小时的时效。它不验证所有内容，也不检查定时器是否启用。
- list 每行依次为 UTC 快照 ID、日志坐标、Alembic 版本、代码提交、引用数和过期缺失数。分别看联合快照、日志归档上界和对象扫描时间。未复制的新文件可能依然只存在于生产桶。
- 临时执行 `"$B" run` 可在部署或批量操作前建立新快照。要等任务成功结束再开始 DDL。只改了 dotenv 也可手动执行 run 及时保存新配置。
- `"$B" verify --id "$ID"` 在断网容器重新导入指定快照，核对引用和后续日志。省略 ID 选择最近快照。`"$B" verify --deep` 额外检查整个窗口的文件和历史凭据，逐一解密对象。验证用的容器正常结束时连同匿名卷一起移除。

## 排查失败

| 现象 | 处理 |
| --- | --- |
| 找不到工具、连接被拒绝、AccessDenied | 核对 root 的 PATH、容器名、S3 端口和账号授权。对象标签读取也需要授权。改完执行 check 和失败的子命令 |
| job-… 上次失败或中断 | 查看对应的 journal。修复后重新运行同一个子命令，再看 status。不要手工改 job 文件 |
| 日志缺口 | 立即保留当前数据和日志，执行 archive 从生产端补齐。源端也已过期时，保留旧链和所有旧快照，按下方办法建立新基线。无法跨缺口连续回放 |
| 源桶缺文件、同键变化、校验不符 | 停止相关写入，保全现状。用下文方法提取旧副本，对比数据库引用和 SHA-256。禁止删除备份来让复制任务通过 |
| 空间不足 | 先检查挂载、磁盘和 inode，评估扩容。绝不能按文件年龄清理 objects 或手工跳过日志。旧对象可能仍在使用 |
| 快照损坏 | 先保留现场。用明确的 --id 恢复其他已知完好的快照。若对象损坏影响数据库抢救，可使用 --database-only |
| 密钥、实例、桶或端点不匹配 | 先核对挂载和配置，确认是否发生了实例重建或迁移。不要改 vault.json、source.json 或日志游标 |

确需重新建立恢复链时，先停定时器，待所有任务退出，保留旧目录、旧私钥及其配置。为旧配置的副本指定旧数据实际路径，使用 --env-file 复查旧快照。为新链准备空目录并重新执行 init、check、run 和验证流程。若原目录是挂载点，先规划新旧挂载，不要在挂载点上直接改名或初始化底层空目录。

强制终止或断电后可能留下 work-* 明文临时目录或 xiehe-recovery-* 沙箱。先确认没有运行中任务，核对具体目录和容器的所属操作，再逐个清理。恢复沙箱可能是管理员刻意保留的，禁止批量删除。

## 选择恢复点

**先保全当前现场，不直接向生产库回放。** 发现误操作后暂停有问题的写入或任务，记录发现时间、业务 ID、操作者和时区。源实例仍可用时尽快归档当前日志、补复制对象。在原件受损时先保留可用副本。生产实例不可用时跳过归档和复制，直接使用已有快照。

```bash
umask 077
B=./scripts/backup/backup.sh
"$B" archive
"$B" copy
"$B" list
"$B" status
read -r -p '输入误操作前的快照 ID ' ID
```

以下三种方式任选一种。每次成功执行 restore 都会新建并保留一个断网、无宿主机端口的 MySQL 容器。普通 restore 只读本机对象副本，不上传对象、不连接生产数据库。失败时自动清理本次沙箱，已写入独立 S3 的对象保留供复查。

**恢复到某次全量快照**

```bash
"$B" restore --id "$ID"
```

**先按时间粗定位**

```bash
# 用事件发生地的真实日期和时区替换示例
"$B" restore --at '2026-12-19T13:59:30+08:00'
```

省略 --id 时选导出完成时间不晚于目标时间的最新快照。时间不能超过 status 的日志上界。按时间在首个达到该秒的事件前停止，同秒多事务、长事务和时钟偏差可能带来误差。正式修复建议用下一种方式。

**按错误事务的位置恢复**

```bash
# 先从所选基线的日志文件开始，按顺序定位误操作所在文件
ls /srv/xiehe-system/backups/binlog/
read -r -p '输入目标日志文件名 ' LOG
"$B" events "$LOG" | less
```

输出是敏感的 UTC 解码事件。搜索 DELETE、UPDATE、表名和记录 ID，找到误操作所在事务之前的 **Anonymous_GTID 事件本身对应的 # at 数值**。例如下列简化输出中的停止位置是 455，不能使用 534 或后面的 Delete_rows 位置。

```text
# at 455
#... end_log_pos 534 ... Anonymous_GTID ...
...
### DELETE FROM ...
```

```bash
read -r -p '输入错误事务的起点 ' POS
"$B" restore --id "$ID" --stop "$LOG:$POS"
```

该事务整体不回放。工具拒绝把普通行事件当作停止位置。mysqlbinlog 可能提示 --database 会过滤跨库事务，本方案只用于单业务库、GTID OFF 场景。恢复后以实际业务数据确认边界。

如果其他文件损坏阻塞了必要的数据库抢救，可显式运行以下命令。它只核验数据库及所需日志，**不会检查影像是否完整**，不能与 --target-env 同用。

```bash
"$B" restore --id "$ID" --stop "$LOG:$POS" --database-only
```

## 检查和提取数据库记录

从恢复输出复制完整的容器名，确认 NetworkMode 为 none，名称以 xiehe-recovery- 开头。根据部署修改下面的数据库名。

```bash
read -r -p '输入刚创建的沙箱容器名 ' BOX
DB=medical_imaging_system
docker inspect --format '{{.Name}} {{.HostConfig.NetworkMode}}' "$BOX"
docker exec -it "$BOX" sh -c \
  'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql -uroot --default-character-set=utf8mb4 "$1"' sh "$DB"
```

在沙箱中核对关联，不要只看记录条数。以下示例中的 1001 替换为待恢复影像 ID。

```sql
SELECT version_num FROM alembic_version;
SELECT id, patient_id, storage_bucket, object_key, storage_etag, file_size,
       annotation_version, is_deleted
FROM image_files WHERE id=1001;
SELECT id, object_key, annotation_version, purged_at
FROM image_file_content_history WHERE image_file_id=1001;
```

例如先把一张影像行导出到独立目录供审查。导出文件可能包含患者信息和标注，禁止直接整份导入线上。

```bash
umask 077
CASE=$(mktemp -d /root/xiehe-recovery.XXXXXXXX)
docker exec "$BOX" sh -c \
  'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysqldump -uroot --no-create-info --complete-insert --skip-triggers --skip-add-locks --hex-blob --set-gtid-purged=OFF "$1" image_files --where="id=1001"' \
  sh "$DB" > "$CASE/image-1001.sql"
```

局部恢复以生产现状为准。先备份受影响的当前行，核对患者、团队、权限、标注版本、历史版本和外键。若只有软删除标志变化，优先核实业务关系再撤销软删除。若记录被物理删除，从沙箱提取缺失记录，先父表后子表，在事务中检查主键、唯一约束和预期行数，有冲突即回滚。不要使用 REPLACE 或覆盖误操作之后新增的正常记录。完整核对可见性、权限、影像下载、标注和报告后再恢复写入。

## 提取单个对象或配置

使用数据库保存的桶名和完整对象键，不要根据文件名或 UUID 推算。以下命令不需要连接生产服务。

```bash
umask 077
B=./scripts/backup/backup.sh
CASE=$(mktemp -d /root/xiehe-recovery.XXXXXXXX)
read -r -p '输入桶名 ' BUCKET
read -r -p '输入完整对象键 ' KEY
"$B" extract --bucket "$BUCKET" --key "$KEY" --output "$CASE/object"
sha256sum "$CASE/object/content"
"$B" config --id "$ID" --output "$CASE/config.tar"
tar -tf "$CASE/config.tar"
```

extract 校验并输出 content 和 metadata.json。保留 JSON 中的 Content-Type、自定义元数据和标签。确认目标确实缺失后，使用单独授权的恢复账号按原桶、原键条件写入，已有同键内容时停止并先处理冲突。重新下载核对 SHA-256。分片对象重传后 ETag 可能改变，需核实当前和历史引用、缩略图后再切换。需要批量写入、核对并调整 ETag 时优先使用下一节的独立目标恢复。日常只读凭据不能承担写入。

配置归档包含项目 dotenv 下非示例的 .env.*，不含 /etc/xiehe-online 私钥和运维配置。先解包到受限的新目录，逐个比较并恢复需要的条目，避免复活已撤销的凭据。

```bash
mkdir -m 0700 "$CASE/env"
tar -xf "$CASE/config.tar" -C "$CASE/env" --no-same-owner
```

## 联合恢复到独立环境

每月演练建议用独立的临时 MinIO 或 RustFS 实例和独立数据卷，限制为宿主机回环访问。使用空的同名私有桶。下例用本机已有 MinIO 镜像，先确认 19000 端口和容器名未占用。使用独立测试凭据，切勿复用生产密钥。

```bash
umask 077
CASE=$(mktemp -d /root/xiehe-drill.XXXXXXXX)
export MINIO_ROOT_USER=xiehe-drill
export MINIO_ROOT_PASSWORD="$(openssl rand -hex 24)"
docker run -d --name xiehe-drill-s3 -p 127.0.0.1:19000:9000 \
  -e MINIO_ROOT_USER -e MINIO_ROOT_PASSWORD \
  -v xiehe-drill-objects:/data quay.io/minio/minio:latest server /data
cat > "$CASE/target.env" <<EOF
S3_ENDPOINT=http://127.0.0.1:19000
S3_ACCESS_KEY=$MINIO_ROOT_USER
S3_SECRET_KEY=$MINIO_ROOT_PASSWORD
MINIO_REGION=us-east-1
EOF
# 等待服务健康后，用临时 mc 容器创建私有桶。按实际桶名修改。
docker run --rm --network container:xiehe-drill-s3 \
  -e MINIO_ROOT_USER -e MINIO_ROOT_PASSWORD --entrypoint /bin/sh \
  quay.io/minio/mc:latest -ec '
    mc alias set drill http://127.0.0.1:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD"
    mc mb drill/medical-image-files drill/medical-user-avatars
    mc anonymous set none drill/medical-image-files
    mc anonymous set none drill/medical-user-avatars'
unset MINIO_ROOT_USER MINIO_ROOT_PASSWORD
```

确认目标端点实际对应独立存储。工具会拒绝配置中相同的源端点，但无法判断两个别名是否通向同一存储。目标凭据需要读取、写入、标签和列桶权限，目标服务必须支持[条件写入](https://docs.aws.amazon.com/AmazonS3/latest/API/API_PutObject.html)。

```bash
B=./scripts/backup/backup.sh
read -r -p '输入待演练的快照 ID ' ID
"$B" restore --id "$ID" --target-env "$CASE/target.env"
# 若需要回放到误操作之前，可在上面命令追加 --stop "$LOG:$POS"
```

恢复程序逐个上传、回读并验算，遇到已有内容会核对并拒绝覆盖差异。失败时目标可能已有部分已验证对象，可在修复原因后对同一个目标重新运行。成功后仅在沙箱中更新变动的 ETag 并清空可重建的缩略图记录。对照原数据库抽查当前影像、历史版本、头像、标注和对象下载。记录所选快照、停止位置、耗时和验证结果。演练到此即可清场。

## 切换与清场

**生产完整恢复才执行切换。** 先封闭写入口并暂停 API、AI Worker 和缩略图 Worker，保留当前数据库卷、对象卷和配置以便回退。恢复数据库和存储到独立环境并完成上面的验证。不要把生产服务接入一次性恢复容器。

从已核实的沙箱导出业务库，导入全新 MySQL 容器。以下例子要求 BOX、DB、CASE 已按上文设置，NEW_MYSQL 必须指向单独创建的空实例。目标初始化账号和业务账号要自行创建。若目标已有业务库，立即停止。不要把 NEW_MYSQL 填成 medical_mysql。

```bash
umask 077
docker exec "$BOX" sh -c \
  'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysqldump -uroot --single-transaction --routines --events --triggers --hex-blob --no-tablespaces --set-gtid-purged=OFF --databases "$1"' \
  sh "$DB" > "$CASE/recovered.sql"
# 核实上一步成功、文件完整，确认目标为隔离空实例后再执行
read -r -p '输入独立空 MySQL 容器名 ' NEW_MYSQL
docker exec -it "$NEW_MYSQL" mysql -uroot -p -e 'SHOW DATABASES'
```

确认无业务库后再执行导入，使用目标容器内配置的凭据。

```bash
(
  set -euo pipefail
  test -s "$CASE/recovered.sql"
  test "$NEW_MYSQL" != medical_mysql
  test "$NEW_MYSQL" != "$BOX"
  # 即便误选了其他已有业务库的实例，也拒绝导入。
  existing=$(docker exec "$NEW_MYSQL" sh -c \
    'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql -uroot -BN -e "SHOW DATABASES"' | \
    awk '!/^(sys|mysql|information_schema|performance_schema)$/ {print}')
  test -z "$existing"
  docker exec -i "$NEW_MYSQL" sh -c \
    'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysql -uroot --binary-mode --default-character-set=utf8mb4' \
    < "$CASE/recovered.sql"
)
```

按 snapshot.json 记录的 Git 和 Alembic 版本核对应用，注意后端入口会自动执行迁移。确认 Docker Compose 实际卷、SDK 内网地址、浏览器与模型签名端点和桶策略均指向经验证的新环境。演练端口不能直接用于容器内服务。核查令牌撤销和 API Key 状态，必要时要求重新登录。检查在途任务和租约，避免回滚[状态 Redis](database.md#状态-redis) 的令牌黑名单或重放 Kafka 旧消息。

先在受控环境核对登录、权限、患者、影像、历史引用和报告。恢复缩略图 Worker 后按[分批回填](../architecture/backend/image-thumbnails.md#分批回填)先预览，再按需补建缩略图。

验证完成再开放业务。切换后用新实例建立独立备份基线并恢复定时器。若需要回退，先重新封闭写入，确认没有需要合并的新数据后再切回原卷和配置。

**只清理已确认不用的临时资源。** 核对容器和卷名，确认没有业务连接。下列命令仅供上述隔离演练结束后使用，真实恢复中仍承担数据的卷必须保留。

```bash
docker inspect --format '{{.Name}} {{.HostConfig.NetworkMode}}' "$BOX"
[[ "$BOX" =~ ^xiehe-recovery-[0-9a-f]{12}$ ]] && docker rm -fv "$BOX"
# 仅当确实创建了本手册的临时演练实例
docker rm -f xiehe-drill-s3
docker volume rm xiehe-drill-objects
```

将导出的敏感数据和临时凭据按需转入安全位置或及时清理。没有切换生产时，原定时任务和应用无需重启。
