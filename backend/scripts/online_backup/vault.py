"""本机备份目录、独占锁、不可覆盖的发布与 age 加密。"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import shutil
import subprocess
import tempfile
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dotenv import dotenv_values

PROJECT = Path(__file__).resolve().parents[3]
DEFAULT_ROOT = Path("/srv/xiehe-system/backups")
DEFAULT_ENV = Path("/etc/xiehe-online/backup.env")


class Failure(Exception):
    """可直接写入运维日志的错误，不包含密钥、SQL 或文件名。"""


def require(condition: object, message: str) -> None:
    if not condition:
        raise Failure(message)


def utc() -> datetime:
    return datetime.now(UTC)


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path: Path) -> dict[str, Any]:
    value = json.loads(path.read_bytes())
    require(isinstance(value, dict), f"无效记录 {path.name}")
    return dict(value)


def save(path: Path, data: dict[str, Any]) -> None:
    # 可变游标也必须原子替换，断电后不允许通过半份记录推进归档。
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write(json.dumps(data, sort_keys=True).encode() + b"\n")
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(stream.name, path)


def settings(path: Path) -> dict[str, str]:
    require(
        path.is_file() and not path.stat().st_mode & 0o077,
        f"{path} 须存在且权限为 0600",
    )
    return {k: v for k, v in dotenv_values(path, interpolate=False).items() if v}


def command(*args: str, **options: Any) -> str:
    result = subprocess.run(args, stdout=subprocess.PIPE, check=True, **options)
    return bytes(result.stdout).decode().strip()


@dataclass(frozen=True)
class Vault:
    root: Path
    config: dict[str, str]
    identity: Path
    recipient: str

    @property
    def database(self) -> str:
        return self.config["MYSQL_DATABASE"]

    @property
    def logs(self) -> Path:
        return self.root / "binlog"

    @property
    def snapshots(self) -> Path:
        return self.root / "snapshots"

    @property
    def objects(self) -> Path:
        return self.root / "objects"

    def space(self) -> int:
        free = shutil.disk_usage(self.root).free
        limit = int(self.config.get("MIN_FREE_MIB", "2048"))
        require(limit > 0 and free >= limit * 1024**2, "备份盘可用空间低于安全阈值")
        return free

    def encrypt(self, source: Path, target: Path) -> None:
        with target.open("xb") as output:
            subprocess.run(
                ["age", "-r", self.recipient, str(source)], stdout=output, check=True
            )

    def decrypt(self, source: Path, target: Path) -> None:
        with target.open("xb") as output:
            subprocess.run(
                ["age", "-d", "-i", self.identity, source], stdout=output, check=True
            )

    def temporary(self) -> tempfile.TemporaryDirectory[str]:
        return tempfile.TemporaryDirectory(prefix="work-", dir=self.root)


@contextmanager
def open_vault(env: Path, *, initialize: bool = False) -> Iterator[Vault]:
    config = settings(env)
    root = Path(config.get("BACKUP_ROOT", str(DEFAULT_ROOT)))
    require(
        root.is_absolute() and not root.is_symlink() and root.is_dir(),
        "请先创建或挂载备份目录",
    )
    require(not root.stat().st_mode & 0o077, "备份目录权限须为 0700")
    root = root.resolve()
    identity = Path(config["AGE_IDENTITY"])
    require(
        identity.is_absolute()
        and identity.is_file()
        and not identity.stat().st_mode & 0o077,
        "age 私钥须使用独立绝对路径且权限为 0600",
    )
    require(
        not identity.resolve().is_relative_to(root)
        and not env.resolve().is_relative_to(root),
        "配置与私钥必须放在备份目录之外",
    )
    recipient = command("age-keygen", "-y", str(identity))
    vault = Vault(root, config, identity, recipient)
    with (root / ".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        marker = root / "vault.json"
        expected = {"format": 1, "recipient": recipient, "database": vault.database}
        if initialize and not marker.exists():
            require(
                not any(p.name not in {".lock", "lost+found"} for p in root.iterdir()),
                "初始化仅接受空目录",
            )
            save(marker, expected)
        require(
            marker.is_file() and read(marker) == expected,
            "请检查挂载点、密钥、库名或先执行 init",
        )
        for path in (vault.snapshots, vault.logs, vault.objects):
            if initialize:
                path.mkdir(exist_ok=True)
            require(path.is_dir() and not path.is_symlink(), "备份目录结构缺失或不安全")
        yield vault
