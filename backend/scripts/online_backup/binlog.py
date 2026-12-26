"""只复制已轮转的原始日志。文件链以最早保留快照为起点。"""

from __future__ import annotations

import os
import re
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .mysql import LOG, Position, Sandbox, Source
from .vault import Vault, command, digest, read, require, save, utc


def number(name: str) -> int:
    require(LOG.fullmatch(name), "非法日志名")
    return int(name.split(".")[1])


def interval(first: str, last: str) -> list[str]:
    start, end = number(first), number(last)
    prefix = first.split(".")[0]
    require(
        last.startswith(prefix + ".") and 0 <= end - start < 1000000, "归档范围错误"
    )
    return [f"{prefix}.{i:06d}" for i in range(start, end + 1)]


def validate(vault: Vault, name: str, *, deep: bool = False) -> dict[str, Any]:
    folder = vault.logs / name
    require((folder / "record.json").is_file(), f"缺少日志 {name}")
    record = read(folder / "record.json")
    archive = folder / "raw.age"
    require(
        record["name"] == name and archive.stat().st_size == record["length"],
        f"日志长度错误 {name}",
    )
    if deep:
        require(digest(archive) == record["sha256"], f"日志校验失败 {name}")
    return record


def store(source: Source, name: str, size: int) -> None:
    vault = source.vault
    folder = vault.logs / name
    vault.space()
    with vault.temporary() as tmp:
        work = Path(tmp)
        raw = work / name
        with raw.open("xb") as output:
            subprocess.run(
                ["docker", "exec", source.container, "cat", f"/var/lib/mysql/{name}"],
                stdout=output,
                check=True,
            )
        require(raw.stat().st_size == size, f"日志复制不完整 {name}")
        subprocess.run(
            ["mysqlbinlog", "--no-defaults", "--verify-binlog-checksum", raw],
            stdout=subprocess.DEVNULL,
            check=True,
        )
        pending = work / "publish"
        pending.mkdir()
        archive = pending / "raw.age"
        vault.encrypt(raw, archive)
        save(
            pending / "record.json",
            {
                "name": name,
                "size": size,
                "length": archive.stat().st_size,
                "sha256": digest(archive),
            },
        )
        pending.rename(folder)


def archive(source: Source, first: str) -> dict[str, Any]:
    vault = source.vault
    state = vault.root / "archive.json"
    previous = read(state) if state.exists() else None
    # 时间上界取轮转之前的源库时钟，不能用复制完成时间估计可恢复区间。
    through = int(source.sql("SELECT UNIX_TIMESTAMP()"))
    source.sql("FLUSH BINARY LOGS")
    rows = [line.split("\t") for line in source.sql("SHOW BINARY LOGS").splitlines()]
    require(len(rows) >= 2, "缺少已关闭的日志")
    closed = {row[0]: int(row[1]) for row in rows[:-1]}
    last = rows[-2][0]
    require(number(rows[-1][0]) == number(last) + 1, "源日志序号不连续")
    if previous:
        require(number(last) > number(previous["last"]), "源 Binlog 序号回退")
    for name in interval(first, last):
        path = vault.logs / name
        if path.exists():
            record = validate(vault, name)
            require(
                closed.get(name, record["size"]) == record["size"],
                f"源日志长度改变 {name}",
            )
        else:
            require(name in closed, f"日志断档且源端已无文件 {name}")
            store(source, name, closed[name])
    result = {"last": last, "through": through, "updated": utc().isoformat()}
    save(state, result)
    return result


def unpack(vault: Vault, name: str, work: Path) -> Path:
    number(name)
    validate(vault, name, deep=True)
    raw = work / name
    vault.decrypt(vault.logs / name / "raw.age", raw)
    return raw


def replay(
    vault: Vault,
    db: Sandbox,
    work: Path,
    start: Position,
    stop: Position | None,
    at: datetime | None,
) -> None:
    cursor = read(vault.root / "archive.json")
    args = [
        "mysqlbinlog",
        "--no-defaults",
        "--verify-binlog-checksum",
        f"--database={db.database}",
        f"--start-position={start.offset}",
    ]
    if stop:
        last = stop.file
        require(
            number(last) <= number(cursor["last"])
            and stop.offset <= validate(vault, last)["size"],
            "终点超出归档范围",
        )
        require(last != start.file or start.offset <= stop.offset, "终点早于快照")
        args.append(f"--stop-position={stop.offset}")
    else:
        assert at is not None
        require(at.timestamp() <= cursor["through"], "目标时间超出已归档范围，请先归档")
        last = cursor["last"]
        args.append(f"--stop-datetime={at.astimezone(UTC):%Y-%m-%d %H:%M:%S}")
    # 同一次 mysqlbinlog / mysql 会话保留跨文件上下文；先完整解密并检查返回码。
    args.extend(str(unpack(vault, name, work)) for name in interval(start.file, last))
    if stop:
        # 只允许停在误操作事务的起始事件，避免把行事件位置当成事务边界。
        event = command(
            "mysqlbinlog",
            "--no-defaults",
            f"--start-position={stop.offset}",
            f"--stop-position={stop.offset + 1}",
            str(work / last),
        )
        require(
            re.search(
                rf"^# at {stop.offset}\n#[^\n]*\bAnonymous_GTID\b", event, re.MULTILINE
            ),
            "终点必须选用误操作的 Anonymous_GTID 事件起始位置",
        )
    sql = work / "replay.sql"
    with sql.open("xb") as output:
        subprocess.run(args, env=os.environ | {"TZ": "UTC"}, stdout=output, check=True)
    db.load(sql)


def inspect_log(vault: Vault, name: str) -> None:
    with vault.temporary() as tmp:
        raw = unpack(vault, name, Path(tmp))
        subprocess.run(
            [
                "mysqlbinlog",
                "--no-defaults",
                "--verify-binlog-checksum",
                "--base64-output=DECODE-ROWS",
                "-vv",
                raw,
            ],
            env=os.environ | {"TZ": "UTC"},
            check=True,
        )
