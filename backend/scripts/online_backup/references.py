"""从导入后的实际数据库提取引用，上传会话和可重建派生物不作为原图。"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, TypeAdapter

from scripts.storage_migration.config import endpoint

from . import objects
from .mysql import Sandbox
from .vault import Vault, require, settings


class Reference(BaseModel):
    table: Literal[
        "image_files", "image_file_content_history", "users", "avatar_content_history"
    ]
    id: int
    bucket: str
    key: str
    etag: str | None
    size: int | None
    optional: bool


class Evidence(BaseModel):
    reference: Reference
    receipt: objects.Receipt | None


manifest = TypeAdapter(list[Evidence])


def references(db: Sandbox, cutoff: int) -> list[Reference]:
    # 软删原图没有物理删除标记。只允许早已过期的记录缺文件并单独计数。
    require(cutoff > 0, "无效的对象保留截止时间")
    # AI 处理失败也会标记 FAILED，原图仍然必须可恢复。
    rows = db.query(f"""
    SELECT JSON_ARRAY('image_files',id,storage_bucket,object_key,storage_etag,file_size,
        COALESCE(is_deleted AND deleted_at < FROM_UNIXTIME({cutoff}),0))
    FROM image_files WHERE status <> 'UPLOADING'
    UNION ALL SELECT JSON_ARRAY('image_file_content_history',id,storage_bucket,object_key,storage_etag,file_size,0)
    FROM image_file_content_history WHERE purged_at IS NULL
    UNION ALL SELECT JSON_ARRAY('users',id,avatar_storage_bucket,avatar_object_key,avatar_storage_etag,NULL,0)
    FROM users WHERE avatar_object_key IS NOT NULL
    UNION ALL SELECT JSON_ARRAY('avatar_content_history',id,storage_bucket,object_key,storage_etag,NULL,0)
    FROM avatar_content_history WHERE purged_at IS NULL
    """)
    result = []
    for line in rows.splitlines():
        table, pk, bucket, key, etag, size, optional = json.loads(line)
        result.append(
            Reference(
                table=table,
                id=pk,
                bucket=bucket,
                key=key,
                etag=etag.strip('"') if etag else None,
                size=size,
                optional=optional,
            )
        )
    return sorted(result, key=lambda ref: (ref.table, ref.id))


def verify(
    vault: Vault,
    refs: list[Reference],
    *,
    source: set[tuple[str, str]] | None = None,
    expected: list[Evidence] | None = None,
) -> list[Evidence]:
    evidence = []
    checked: dict[Path, objects.Receipt] = {}
    for ref in refs:
        folder = objects.location(vault, ref.bucket, ref.key)
        message = f"{ref.table}/{ref.id} 对象 {folder.name}"
        if ref.optional and not folder.exists():
            evidence.append(Evidence(reference=ref, receipt=None))
            continue
        require(folder.exists(), f"缺少备份 {message}")
        if source is not None and not ref.optional:
            require((ref.bucket, ref.key) in source, f"源桶缺少必要文件 {message}")
        if folder not in checked:
            checked[folder] = objects.receipt(folder, verify=True)
        record = checked[folder]
        require(ref.size is None or record.size == ref.size, f"文件大小不符 {message}")
        require(not ref.etag or record.etag == ref.etag, f"ETag 不符 {message}")
        evidence.append(Evidence(reference=ref, receipt=record))
    if expected is not None:
        require(evidence == expected, "快照引用与备份清单不一致")
    return evidence


def restore_objects(
    vault: Vault, db: Sandbox, records: list[Evidence], env: Path
) -> None:
    config = settings(env)
    require(
        endpoint(config["S3_ENDPOINT"]) != endpoint(vault.config["S3_ENDPOINT"]),
        "禁止批量恢复到源端点",
    )
    target = objects.client(config)
    etags: dict[Path, str] = {}
    updates = []
    for item in records:
        if not item.receipt:
            continue
        ref = item.reference
        require(ref.bucket in objects.buckets(vault), "快照引用未配置的桶")
        folder = objects.location(vault, ref.bucket, ref.key)
        if folder not in etags:
            etags[folder] = objects.upload(vault, target, folder)
        etag = etags[folder]
        require(re.fullmatch(r"[A-Za-z0-9_-]+", etag), "目标 ETag 格式不支持")
        if etag != ref.etag:
            column = "avatar_storage_etag" if ref.table == "users" else "storage_etag"
            updates.append(
                f"UPDATE {ref.table} SET {column}='{etag}' WHERE id={ref.id};"
            )
    # 恢复桶只写必需对象，沙箱清空旧派生引用，切换后显式 backfill。
    with vault.temporary() as tmp:
        sql = Path(tmp) / "metadata.sql"
        sql.write_text(
            f"USE `{vault.database}`;\nSTART TRANSACTION;\n"
            + "\n".join(updates)
            + "\nDELETE FROM image_file_derivatives;\nCOMMIT;\n"
        )
        db.load(sql)
    print(
        f"恢复并回读校验 {len(etags)} 个对象，沙箱已更新 {len(updates)} 处 ETag，请重建缩略图"
    )
