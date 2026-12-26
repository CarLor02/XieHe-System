"""独立备份契约，测试不连接运行中的数据库或对象桶。"""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from scripts.online_backup import binlog, objects, references, snapshots
from scripts.online_backup.mysql import Position
from scripts.online_backup.vault import Failure, Vault, digest, save


@pytest.fixture()
def vault(tmp_path: Path) -> Vault:
    result = Vault(tmp_path, {}, tmp_path / "identity", "")
    result.snapshots.mkdir()
    result.logs.mkdir()
    result.objects.mkdir()
    return result


def snapshot(vault: Vault, moment: datetime, sequence: int) -> snapshots.Snapshot:
    name = moment.strftime("%Y%m%dT%H%M%S%fZ")
    folder = vault.snapshots / name
    folder.mkdir()
    sql = folder / "database.sql.zst.age"
    sql.write_bytes(b"db")
    config = folder / "config.tar.age"
    config.write_bytes(b"config")
    manifest = folder / "references.json.age"
    manifest.write_bytes(b"refs")
    entry = snapshots.Snapshot(
        id=name,
        dumped=moment,
        position=f"binlog.{sequence:06d}:157",
        cutoff=1,
        revision="0010_avatar_versions",
        commit="demo",
        database_sha256=digest(sql),
        config_sha256=digest(config),
        manifest_sha256=digest(manifest),
        references=0,
        expired_missing=0,
    )
    path = folder / "snapshot.json"
    save(path, entry.model_dump(mode="json"))
    (folder / "SUCCESS").write_text(digest(path))
    return entry


def test_prune_requires_continuous_logs_and_keeps_pre_window_baseline(vault):
    today = datetime.now(UTC)
    entries = [
        snapshot(vault, today - timedelta(days=days), i)
        for i, days in enumerate((50, 37, 34, 0), 1)
    ]
    save(vault.root / "archive.json", {"last": "binlog.000004"})
    (vault.objects / "old").touch()
    for i in (1, 2, 4, 3):
        if i == 3:
            with pytest.raises(Failure, match="缺少日志"):
                snapshots.prune(vault)
            assert snapshots.snapshots(vault) == entries
        folder = vault.logs / f"binlog.{i:06d}"
        folder.mkdir()
        raw = folder / "raw.age"
        raw.write_bytes(b"log")
        save(
            folder / "record.json",
            {"name": folder.name, "length": 3, "sha256": digest(raw)},
        )
    snapshots.prune(vault)
    assert snapshots.snapshots(vault) == entries[1:]
    assert sorted(p.name for p in vault.logs.iterdir()) == [
        "binlog.000002",
        "binlog.000003",
        "binlog.000004",
    ]
    assert (vault.objects / "old").is_file()


def test_bad_success_marker_is_rejected_but_does_not_block_named_recovery(vault):
    now = datetime.now(UTC)
    old = snapshot(vault, now - timedelta(days=1), 1)
    current = snapshot(vault, now, 2)
    (vault.snapshots / current.id / "SUCCESS").write_text("bad")
    with pytest.raises(Failure):
        snapshots.select(vault, None)
    assert snapshots.select(vault, old.id) == old


@pytest.mark.parametrize(
    "coordinate", ["../binlog.000001:4", "binlog.000003:0", "/tmp/a.000009:4"]
)
def test_invalid_log_positions(coordinate):
    with pytest.raises(Failure):
        Position.parse(coordinate)


def test_legacy_keys_never_become_filesystem_paths_and_corruption_fails(vault):
    ref = references.Reference(
        table="image_file_content_history",
        id=7,
        bucket="images",
        key="../../旧图.png",
        size=3,
        etag="old",
        optional=False,
    )
    folder = objects.location(vault, ref.bucket, ref.key)
    assert folder.resolve().is_relative_to(vault.objects)
    assert folder != objects.location(vault, "avatars", ref.key)
    with pytest.raises(Failure, match="缺少备份"):
        references.verify(vault, [ref])
    folder.mkdir(parents=True)
    data = folder / "data.age"
    meta = folder / "meta.age"
    data.write_bytes(b"encrypted")
    meta.write_bytes(b"metadata")
    save(
        folder / "record.json",
        dict(
            size=3,
            etag="old",
            sha256="sha",
            data_sha256=digest(data),
            meta_sha256=digest(meta),
            length=data.stat().st_size,
        ),
    )
    assert references.verify(vault, [ref])[0].receipt is not None
    with pytest.raises(Failure, match="源桶缺少"):
        references.verify(vault, [ref], source=set())
    with pytest.raises(Failure, match="ETag"):
        references.verify(vault, [ref.model_copy(update={"etag": "new"})])
    data.write_bytes(b"corrupted")
    with pytest.raises(Failure, match="密文损坏"):
        references.verify(vault, [ref])


def test_expired_missing_image_cannot_hide_other_required_references(vault):
    expired = references.Reference(
        table="image_files",
        id=9,
        bucket="images",
        key="shared",
        size=10,
        etag=None,
        optional=True,
    )
    assert references.verify(vault, [expired])[0].receipt is None
    current = expired.model_copy(update={"optional": False, "id": 10})
    with pytest.raises(Failure):
        references.verify(vault, [expired, current])


def test_binlog_chain_cannot_change_prefix_or_go_backwards():
    assert binlog.interval("binlog.000099", "binlog.000100") == [
        "binlog.000099",
        "binlog.000100",
    ]
    with pytest.raises(Failure):
        binlog.interval("binlog.000003", "binlog.000002")
    with pytest.raises(Failure):
        binlog.interval("binlog.000001", "other.000002")
