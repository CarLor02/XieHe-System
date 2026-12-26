"""以桶和原始键寻址的只增不删副本。旧键不参与本机路径拼接。"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from mypy_boto3_s3.client import S3Client
from pydantic import BaseModel

from scripts.storage_migration import s3
from scripts.storage_migration.artifacts import ObjectState
from scripts.storage_migration.config import endpoint, required, s3_client

from .vault import Vault, digest, read, require, save, utc


class Receipt(BaseModel):
    size: int
    etag: str
    sha256: str
    data_sha256: str
    meta_sha256: str
    length: int


def client(config: dict[str, str]) -> S3Client:
    return s3_client(
        endpoint(config["S3_ENDPOINT"]),
        required(config, "S3_ACCESS_KEY"),
        required(config, "S3_SECRET_KEY"),
        config,
    )


def buckets(vault: Vault) -> list[str]:
    return [
        vault.config.get("IMAGE_FILE_BUCKET", "medical-image-files"),
        vault.config.get("USER_AVATAR_BUCKET", "medical-user-avatars"),
    ]


def identifier(bucket: str, key: str) -> str:
    return hashlib.sha256(f"{bucket}\0{key}".encode()).hexdigest()


def location(vault: Vault, bucket: str, key: str) -> Path:
    name = identifier(bucket, key)
    return vault.objects / name[:2] / name


def receipt(folder: Path, *, verify: bool = False) -> Receipt:
    record = Receipt.model_validate(read(folder / "record.json"))
    data = folder / "data.age"
    meta = folder / "meta.age"
    require(
        data.stat().st_size == record.length and meta.is_file(),
        f"对象副本不完整 {folder.name}",
    )
    if verify:
        require(
            digest(data) == record.data_sha256 and digest(meta) == record.meta_sha256,
            f"对象密文损坏 {folder.name}",
        )
    return record


def extract(vault: Vault, folder: Path, output: Path) -> ObjectState:
    record = receipt(folder, verify=True)
    meta = output / "metadata.json"
    data = output / "content"
    vault.decrypt(folder / "meta.age", meta)
    state = ObjectState.model_validate_json(meta.read_bytes())
    require(
        identifier(state.bucket, state.key) == folder.name
        and state.etag == record.etag,
        "对象元数据不匹配",
    )
    vault.decrypt(folder / "data.age", data)
    require(
        data.stat().st_size == record.size == state.size
        and digest(data) == record.sha256,
        "对象明文校验失败",
    )
    return state


def backup_one(
    vault: Vault, source: S3Client, bucket: str, key: str, folder: Path
) -> None:
    vault.space()
    state = s3.inspect(source, bucket, key)
    with vault.temporary() as tmp:
        work = Path(tmp)
        pending = work / folder.name
        pending.mkdir()
        raw = work / "object"
        with raw.open("xb") as stream:
            sha = s3.download(source, state, stream)
        s3.assert_state(source, state)
        metadata = work / "source.json"
        metadata.write_text(state.model_dump_json())
        data = pending / "data.age"
        meta = pending / "meta.age"
        vault.encrypt(raw, data)
        vault.encrypt(metadata, meta)
        save(
            pending / "record.json",
            Receipt(
                size=state.size,
                etag=state.etag,
                sha256=sha,
                data_sha256=digest(data),
                meta_sha256=digest(meta),
                length=data.stat().st_size,
            ).model_dump(),
        )
        raw.unlink()
        extract(vault, pending, work)
        folder.parent.mkdir(exist_ok=True)
        pending.rename(folder)


def copy_objects(vault: Vault) -> set[tuple[str, str]]:
    source = client(vault.config)
    started = utc().isoformat()
    items = s3.listing(source, buckets(vault))
    added = 0
    for (bucket, key), (size, etag, _) in items.items():
        folder = location(vault, bucket, key)
        if not folder.exists():
            backup_one(vault, source, bucket, key, folder)
            added += 1
        local = receipt(folder)
        require(
            (local.size, local.etag) == (size, etag),
            f"同键对象内容发生变化，已保护旧副本 {folder.name}",
        )
    save(
        vault.root / "objects.json",
        {
            "started": started,
            "updated": utc().isoformat(),
            "total": len(items),
            "added": added,
        },
    )
    print(f"源桶对象 {len(items)}，新增副本 {added}")
    return set(items)


def verify_all(vault: Vault) -> None:
    count = 0
    for folder in vault.objects.glob("*/*"):
        with vault.temporary() as tmp:
            extract(vault, folder, Path(tmp))
        count += 1
    print(f"已解密并校验 {count} 份对象副本")


def upload(vault: Vault, target: S3Client, folder: Path) -> str:
    with vault.temporary() as tmp:
        work = Path(tmp)
        state = extract(vault, folder, work)
        existing = s3.maybe_inspect(target, state.bucket, state.key)
        if existing is None:
            # 条件写防止检查和写入之间其他客户端创建同键对象。
            extra: dict[str, Any] = {**state.headers, "Metadata": state.metadata}
            if state.tags:
                extra["Tagging"] = urlencode(state.tags)
            require(
                state.size <= 5 * 1024**3, "单对象超过 5 GiB，请使用 extract 单独恢复"
            )
            with (work / "content").open("rb") as body:
                target.put_object(
                    Bucket=state.bucket,
                    Key=state.key,
                    Body=body,
                    IfNoneMatch="*",
                    **extra,
                )
            existing = s3.inspect(target, state.bucket, state.key)
        require(
            s3.metadata_matches(state, existing)
            and s3.download(target, existing) == receipt(folder).sha256,
            f"目标端已有冲突或上传校验失败 {folder.name}",
        )
        return existing.etag
