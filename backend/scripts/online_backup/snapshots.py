"""每日联合快照、验证、保留窗口与离线恢复。"""

from __future__ import annotations

import re
import shutil
import subprocess
import tarfile
from datetime import datetime, timedelta
from pathlib import Path

from pydantic import BaseModel

from scripts.storage_migration import s3

from . import binlog, objects, references
from .mysql import LOG, Position, Source, sandbox
from .vault import PROJECT, Vault, command, digest, read, require, save, utc

ID = re.compile(r"[0-9]{8}T[0-9]{12}Z")


class Snapshot(BaseModel):
    id: str
    dumped: datetime
    position: str
    cutoff: int
    revision: str
    commit: str
    database_sha256: str
    config_sha256: str
    manifest_sha256: str
    references: int
    expired_missing: int


def load_snapshot(vault: Vault, name: str) -> Snapshot:
    folder = vault.snapshots / name
    require(
        ID.fullmatch(name) and folder.is_dir() and not folder.is_symlink(),
        "未知的快照目录",
    )
    path = folder / "snapshot.json"
    require(
        (folder / "SUCCESS").read_text().strip() == digest(path), f"快照标记无效 {name}"
    )
    entry = Snapshot.model_validate(read(path))
    require(entry.id == name, "快照名称不匹配")
    return entry


def snapshots(vault: Vault) -> list[Snapshot]:
    return [load_snapshot(vault, p.name) for p in sorted(vault.snapshots.iterdir())]


def check_files(vault: Vault, entry: Snapshot, *, deep: bool) -> None:
    for name, checksum in (
        ("database.sql.zst.age", entry.database_sha256),
        ("references.json.age", entry.manifest_sha256),
        ("config.tar.age", entry.config_sha256),
    ):
        path = vault.snapshots / entry.id / name
        require(
            path.is_file() and (not deep or digest(path) == checksum),
            f"快照文件缺失或损坏 {entry.id}/{name}",
        )


def check_source(vault: Vault, *, bind: bool = True) -> Source:
    vault.space()
    source = Source(vault)
    info = source.check()
    # 防止重建数据卷、换库或切换端点后把两条恢复链悄悄拼在一起。
    identity = {
        "uuid": info["server_uuid"],
        "base": info["base"],
        "buckets": objects.buckets(vault),
        "endpoint": vault.config["S3_ENDPOINT"],
    }
    path = vault.root / "source.json"
    if not path.exists():
        require(
            not any(vault.snapshots.iterdir()) and not any(vault.logs.iterdir()),
            "缺少源实例标识",
        )
        if not bind:
            return source
        save(path, identity)
    require(read(path) == identity, "生产实例或存储配置已更换，请建立新的独立基线")
    return source


def check(vault: Vault) -> None:
    for name in ("docker", "age", "age-keygen", "zstd", "mysqlbinlog"):
        require(shutil.which(name), f"缺少 {name}")
    source = check_source(vault, bind=False)
    client = objects.client(vault.config)
    for bucket in objects.buckets(vault):
        response = client.list_objects_v2(Bucket=bucket, MaxKeys=1)
        if response.get("Contents"):
            s3.inspect(client, bucket, response["Contents"][0]["Key"])
    command(
        "docker",
        "image",
        "inspect",
        "--format",
        "{{.Id}}",
        vault.config.get("SANDBOX_IMAGE", "mysql:8.0"),
    )
    print(
        f"检查通过，源库 {source.sql('SELECT VERSION()')}，源日志有效期（秒） {source.sql('SELECT @@binlog_expire_logs_seconds')}"
    )


def config_archive(vault: Vault, work: Path, folder: Path) -> str:
    dotenv = Path(vault.config.get("CONFIG_DIR", str(PROJECT / "dotenv")))
    files = sorted(p for p in dotenv.glob(".env.*") if not p.name.endswith(".example"))
    require(files and (dotenv / ".env.database").is_file(), "缺少项目 dotenv 配置")
    raw = work / "config.tar"
    with tarfile.open(raw, "w") as tar:
        for path in files:
            require(
                path.is_file()
                and not path.is_symlink()
                and path.resolve() != vault.identity.resolve(),
                "配置目录含非普通文件或密钥",
            )
            tar.add(path, arcname=path.name, recursive=False)
    encrypted = folder / "config.tar.age"
    vault.encrypt(raw, encrypted)
    raw.unlink()
    return digest(encrypted)


def export_config(vault: Vault, entry: Snapshot, output: Path) -> None:
    archive = vault.snapshots / entry.id / "config.tar.age"
    require(digest(archive) == entry.config_sha256, "配置密文校验失败")
    vault.decrypt(archive, output)


def capture(
    vault: Vault, source: Source, work: Path, previous: list[Snapshot]
) -> Snapshot:
    staged = work / "pending"
    staged.mkdir()
    name = utc().strftime("%Y%m%dT%H%M%S%fZ")
    position = source.dump(work, staged)
    dumped = utc()
    days = int(vault.config.get("OBJECT_RETENTION_DAYS", "45"))
    require(days >= 35, "生产对象保留期不得短于备份窗口")
    cutoff = int((dumped - timedelta(days=days)).timestamp())
    first = Position.parse(previous[0].position).file if previous else position.file
    binlog.archive(source, first)
    require(
        position.offset <= binlog.validate(vault, position.file, deep=True)["size"],
        "快照坐标超出日志范围",
    )
    config_sha = config_archive(vault, work, staged)
    items = objects.copy_objects(vault)
    sql_sha = digest(staged / "database.sql.zst.age")
    with sandbox(vault) as db:
        db.import_dump(vault, staged, sql_sha, work)
        revision = db.query("SELECT version_num FROM alembic_version")
        require(revision and "\n" not in revision, "未找到唯一迁移版本")
        evidence = references.verify(
            vault, references.references(db, cutoff), source=items
        )
    document = work / "references.json"
    document.write_bytes(references.manifest.dump_json(evidence))
    encrypted = staged / "references.json.age"
    vault.encrypt(document, encrypted)
    rev = subprocess.run(
        ["git", "-C", str(PROJECT), "rev-parse", "HEAD"], capture_output=True, text=True
    )
    result = Snapshot(
        id=name,
        dumped=dumped,
        position=str(position),
        cutoff=cutoff,
        revision=revision,
        commit=rev.stdout.strip() or "unknown",
        database_sha256=sql_sha,
        config_sha256=config_sha,
        manifest_sha256=digest(encrypted),
        references=len(evidence),
        expired_missing=sum(item.receipt is None for item in evidence),
    )
    save(staged / "snapshot.json", result.model_dump(mode="json"))
    (staged / "SUCCESS").write_text(digest(staged / "snapshot.json") + "\n")
    staged.rename(vault.snapshots / name)
    return result


def retain(entries: list[Snapshot], now: datetime) -> list[Snapshot]:
    # 窗口开始时通常没有恰好同一秒的快照，必须额外保留此前最近的基线。
    cutoff = now - timedelta(days=35)
    before = [i for i, item in enumerate(entries) if item.dumped <= cutoff]
    return entries[min(before[-1], max(0, len(entries) - 2)) :] if before else entries


def prune(vault: Vault) -> None:
    entries = snapshots(vault)
    keep = retain(entries, utc())
    if len(entries) == len(keep):
        return
    anchor = keep[0]
    check_files(vault, anchor, deep=True)
    start = Position.parse(anchor.position).file
    for name in binlog.interval(start, read(vault.root / "archive.json")["last"]):
        binlog.validate(vault, name, deep=True)
    for entry in entries[: -len(keep)]:
        # 先移出快照索引，再删除。即使清理中断也不会留下半份可见快照。
        with vault.temporary() as tmp:
            (vault.snapshots / entry.id).rename(Path(tmp) / entry.id)
    for folder in vault.logs.iterdir():
        if (
            LOG.fullmatch(folder.name)
            and folder.name.split(".")[0] == start.split(".")[0]
            and binlog.number(folder.name) < binlog.number(start)
        ):
            shutil.rmtree(folder)


def run(vault: Vault) -> None:
    source = check_source(vault)
    with vault.temporary() as tmp:
        entry = capture(vault, source, Path(tmp), snapshots(vault))
    print(
        f"联合快照 {entry.id} 已验证，引用 {entry.references}，过期缺失 {entry.expired_missing}，坐标 {entry.position}"
    )
    prune(vault)


def archive(vault: Vault) -> None:
    source = check_source(vault)
    entries = snapshots(vault)
    require(entries, "请先执行 run 建立首个快照")
    state = binlog.archive(source, Position.parse(entries[0].position).file)
    print(f"已归档至 {state['last']}")


def select(vault: Vault, selected: str | None, at: datetime | None = None) -> Snapshot:
    # 允许点名恢复完好的旧快照，即使另一个目录的成功标记损坏。
    candidates = [load_snapshot(vault, selected)] if selected else snapshots(vault)
    entries = [item for item in candidates if not at or item.dumped <= at]
    require(entries, "没有符合条件的已验证快照")
    return entries[-1]


def load_manifest(
    vault: Vault, entry: Snapshot, work: Path
) -> list[references.Evidence]:
    encrypted = vault.snapshots / entry.id / "references.json.age"
    require(digest(encrypted) == entry.manifest_sha256, "清单校验失败")
    document = work / "refs.json"
    vault.decrypt(encrypted, document)
    return references.manifest.validate_json(document.read_bytes())


def recover(
    vault: Vault,
    entry: Snapshot,
    *,
    keep: bool = False,
    at: datetime | None = None,
    stop: Position | None = None,
    target: Path | None = None,
    database_only: bool = False,
) -> None:
    require(
        not database_only or (keep and target is None), "仅允许在隔离恢复中抢救数据库"
    )
    folder = vault.snapshots / entry.id
    with vault.temporary() as tmp, sandbox(vault, keep=keep) as db:
        work = Path(tmp)
        db.import_dump(vault, folder, entry.database_sha256, work)
        require(
            db.query("SELECT version_num FROM alembic_version") == entry.revision,
            "迁移版本不符",
        )
        if database_only:
            if at or stop:
                binlog.replay(vault, db, work, Position.parse(entry.position), stop, at)
            print("仅恢复数据库，未验证对象完整性，禁止直接切换生产")
            return
        expected = load_manifest(vault, entry, work)
        rows = references.verify(
            vault, references.references(db, entry.cutoff), expected=expected
        )
        if at or stop:
            binlog.replay(vault, db, work, Position.parse(entry.position), stop, at)
            rows = references.verify(vault, references.references(db, entry.cutoff))
        if target:
            references.restore_objects(vault, db, rows, target)
        print(
            f"已导入 {entry.id}，引用 {len(rows)}，过期缺失 {sum(r.receipt is None for r in rows)}"
        )


def verify(vault: Vault, entry: Snapshot, deep: bool) -> None:
    with vault.temporary() as tmp:
        export_config(vault, entry, Path(tmp) / "config.tar")
    recover(vault, entry)
    first = entry
    if deep:
        entries = snapshots(vault)
        first = entries[0]
        for previous in entries:
            check_files(vault, previous, deep=True)
            with vault.temporary() as tmp:
                for item in load_manifest(vault, previous, Path(tmp)):
                    if item.receipt:
                        folder = objects.location(
                            vault, item.reference.bucket, item.reference.key
                        )
                        require(
                            folder.is_dir() and objects.receipt(folder) == item.receipt,
                            f"历史快照 {previous.id} 的对象副本缺失或不匹配 {folder.name}",
                        )
    for name in binlog.interval(
        Position.parse(first.position).file, read(vault.root / "archive.json")["last"]
    ):
        binlog.validate(vault, name, deep=True)
    if deep:
        objects.verify_all(vault)
    print("快照与日志校验通过")
