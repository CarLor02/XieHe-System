"""源端只执行检查、导出和轮转。导入只接受新建且断网的容器。"""

from __future__ import annotations

import os
import re
import secrets
import subprocess
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path

from .vault import Failure, Vault, command, digest, require

LOG = re.compile(r"([A-Za-z0-9_-]+)\.(\d{6,})")
COORDINATE = re.compile(
    rb"^-- CHANGE (?:REPLICATION SOURCE TO SOURCE|MASTER TO MASTER)_LOG_FILE='([^']+)', (?:SOURCE|MASTER)_LOG_POS=(\d+);"
)


@dataclass(frozen=True)
class Position:
    file: str
    offset: int

    def __post_init__(self) -> None:
        require(LOG.fullmatch(self.file) and self.offset >= 4, "无效 Binlog 坐标")

    def __str__(self) -> str:
        return f"{self.file}:{self.offset}"

    @classmethod
    def parse(cls, value: str) -> Position:
        name, offset = value.split(":")
        return cls(name, int(offset))


@dataclass(frozen=True)
class Source:
    vault: Vault

    @property
    def container(self) -> str:
        return self.vault.config.get("MYSQL_CONTAINER", "medical_mysql")

    def execute(self, *args: str, output: Path | None = None) -> str:
        config = self.vault.config
        require(re.fullmatch(r"[A-Za-z0-9_]+", self.vault.database), "无效数据库名")
        cmd = [
            "docker",
            "exec",
            "-e",
            "MYSQL_PWD",
            self.container,
            args[0],
            "--no-defaults",
            "-u",
            config["MYSQL_USER"],
            *args[1:],
        ]
        env = os.environ | {"MYSQL_PWD": config["MYSQL_PASSWORD"]}
        if output is None:
            return command(*cmd, env=env)
        with output.open("xb") as stream:
            subprocess.run(cmd, env=env, stdout=stream, check=True)
        return ""

    def sql(self, query: str) -> str:
        return self.execute("mysql", "-BN", "--raw", self.vault.database, "-e", query)

    def check(self) -> dict[str, str]:
        info = self.sql(
            "SELECT VERSION(),@@server_uuid,@@log_bin_basename,@@gtid_mode,"
            "@@binlog_format,@@binlog_row_image,@@sync_binlog,@@binlog_encryption,"
            "@@binlog_expire_logs_seconds,@@log_bin"
        ).split("\t")
        version, uuid, base, *flags = info
        require(
            version.startswith("8.0.")
            and int(version.split(".")[2].split("-")[0]) >= 26,
            "需要 MySQL 8.0.26+ 的 8.0 系列",
        )
        require(
            flags[:5] == ["OFF", "ROW", "FULL", "1", "0"] and flags[-1] == "1",
            "需要 GTID OFF、ROW、FULL、sync_binlog=1、未加密的源 Binlog",
        )
        require(
            int(flags[5]) == 0 or int(flags[5]) >= 86400, "源 Binlog 保留时间应至少一天"
        )
        require(
            re.fullmatch(r"/var/lib/mysql/[A-Za-z0-9_-]+", base),
            "仅支持项目容器默认数据目录内的 Binlog",
        )
        counts = self.sql(
            "SELECT COUNT(*), SUM(engine <> 'InnoDB') FROM information_schema.tables WHERE table_schema=DATABASE() AND table_type='BASE TABLE'"
        )
        require(counts.split("\t")[-1] == "0", "业务库为空或存在非 InnoDB 表")
        # 默认镜像的服务端与导出工具同版本，宿主机另备官方 mysqlbinlog。
        require(
            "Ver 8.0." in command("mysqlbinlog", "--no-defaults", "--version"),
            "需要 MySQL 8.0 的 mysqlbinlog",
        )
        require(
            len(self.sql("SHOW MASTER STATUS").split("\t")) == 2, "不支持 Binlog 过滤器"
        )
        return {
            "server_uuid": uuid,
            "base": base,
            "version": version,
            "expires": flags[5],
        }

    def dump(self, work: Path, folder: Path) -> Position:
        raw = work / "dump.sql"
        self.execute(
            "mysqldump",
            "--default-character-set=utf8mb4",
            "--single-transaction",
            "--quick",
            "--source-data=2",
            "--routines",
            "--events",
            "--triggers",
            "--hex-blob",
            "--no-tablespaces",
            "--set-gtid-purged=OFF",
            "--databases",
            self.vault.database,
            output=raw,
        )
        with raw.open("rb") as stream:
            match = re.search(COORDINATE.pattern, stream.read(65536), re.MULTILINE)
        if match is None:
            raise Failure("导出文件中缺少受支持的 Binlog 坐标")
        position = Position(match.group(1).decode(), int(match.group(2)))
        compressed = work / "dump.zst"
        command("zstd", "-q", "-T2", "-3", str(raw), "-o", str(compressed))
        raw.unlink()
        self.vault.encrypt(compressed, folder / "database.sql.zst.age")
        compressed.unlink()
        return position


@dataclass(frozen=True)
class Sandbox:
    container: str
    database: str

    def mysql(self, *args: str) -> list[str]:
        return [
            "docker",
            "exec",
            "-i",
            self.container,
            "sh",
            "-c",
            'export MYSQL_PWD="$MYSQL_ROOT_PASSWORD"; exec mysql --no-defaults -uroot --binary-mode --default-character-set=utf8mb4 "$@"',
            "mysql",
            *args,
        ]

    def query(self, query: str) -> str:
        return command(*self.mysql("-BN", "--raw", self.database, "-e", query))

    def load(self, path: Path) -> None:
        with path.open("rb") as stream:
            subprocess.run(
                self.mysql(), stdin=stream, stdout=subprocess.DEVNULL, check=True
            )

    def import_dump(
        self, vault: Vault, folder: Path, checksum: str, work: Path
    ) -> None:
        archive = folder / "database.sql.zst.age"
        require(digest(archive) == checksum, "数据库密文校验失败")
        compressed = work / "restore.zst"
        vault.decrypt(archive, compressed)
        sql = work / "restore.sql"
        command("zstd", "-dq", str(compressed), "-o", str(sql))
        compressed.unlink()
        self.load(sql)
        sql.unlink()


@contextmanager
def sandbox(vault: Vault, *, keep: bool = False) -> Iterator[Sandbox]:
    name = f"xiehe-recovery-{secrets.token_hex(6)}"
    # 不发布端口、不挂载生产卷，不启动事件调度器或应用任务。
    container = command(
        "docker",
        "run",
        "-d",
        "--name",
        name,
        "--network",
        "none",
        "-e",
        "MYSQL_ROOT_PASSWORD",
        vault.config.get("SANDBOX_IMAGE", "mysql:8.0"),
        "--skip-networking",
        "--skip-log-bin",
        "--event-scheduler=OFF",
        "--local-infile=OFF",
        "--max-allowed-packet=512M",
        env=os.environ | {"MYSQL_ROOT_PASSWORD": secrets.token_hex(24)},
    )
    retain = False
    try:
        instance = Sandbox(container, vault.database)
        for _ in range(120):
            # 镜像初始化期间会启动临时 mysqld，必须等待 PID 1 切换后再导入。
            if (
                subprocess.run(
                    [
                        "docker",
                        "exec",
                        container,
                        "sh",
                        "-c",
                        'test "$(cat /proc/1/comm)" = mysqld && MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot -e "SELECT 1"',
                    ],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                ).returncode
                == 0
            ):
                break
            time.sleep(1)
        else:
            raise TimeoutError("临时 MySQL 启动超时")
        yield instance
        retain = keep
        if retain:
            print(f"隔离 MySQL 容器 {name}，数据库 {vault.database}")
    finally:
        if not retain:
            command("docker", "rm", "-fv", container)
