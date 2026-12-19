"""只读对账，列出超过保留期的对象和无引用文件。"""

import argparse
import json
import os
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from botocore.exceptions import BotoCoreError, ClientError
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.contexts.object_lifecycle.domain import ObjectRetentionPolicy
from app.contexts.object_lifecycle.domain.inventory import ObjectReferences
from app.contexts.object_lifecycle.infrastructure.persistence import collect_references

# 独立 CLI 不经过 FastAPI 启动流程，需注册 User 的团队关系。
from app.contexts.teams.infrastructure.persistence import TeamMembership  # noqa: F401
from app.core.config import settings
from scripts.storage_migration.artifacts import MigrationError
from scripts.storage_migration.config import (
    database_engine,
    endpoint,
    source_client,
    values,
)
from scripts.storage_migration.s3 import listing


def report(
    refs: ObjectReferences,
    objects: dict[tuple[str, str], tuple[int, str, str]],
    *,
    cutoff: datetime,
) -> dict[str, Any]:
    # 先列对象再查数据库，仍在上传、刚写入和暂未提交的数据不列为孤立候选。
    orphans = [
        {"bucket": bucket, "object_key": key, "last_modified": modified, "size": size}
        for (bucket, key), (size, _, modified) in objects.items()
        if not refs.counts[bucket, key] and datetime.fromisoformat(modified) < cutoff
    ]
    expired = [
        asdict(c) for c in refs.candidates() if (c.bucket, c.object_key) in objects
    ]
    return {
        "dry_run": True,
        "objects": len(objects),
        "expired": expired,
        "possible_orphans": orphans,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="只读检查业务桶的过期和疑似孤立对象")
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.set_defaults(database_url=None)
    args = parser.parse_args()
    config = values(args.env_file)
    source = source_client(
        endpoint(config.get("MIGRATION_SOURCE_ENDPOINT", "http://127.0.0.1:9000")),
        config,
    )
    buckets = [
        config.get("IMAGE_FILE_BUCKET", settings.IMAGE_FILE_BUCKET),
        config.get("USER_AVATAR_BUCKET", settings.USER_AVATAR_BUCKET),
    ]
    days = int(config.get("OBJECT_RETENTION_DAYS", settings.OBJECT_RETENTION_DAYS))
    if days < 1:
        parser.error("保留天数必须大于零")
    policy = ObjectRetentionPolicy(days)
    objects = listing(source, buckets)
    engine = database_engine(args, config)
    try:
        with Session(engine) as session:
            now = datetime.now()
            refs = collect_references(session, cutoff=policy.cutoff(now), now=now)
    finally:
        engine.dispose()
    result = report(refs, objects, cutoff=policy.cutoff(datetime.now(timezone.utc)))
    with os.fdopen(
        os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600),
        "w",
        encoding="utf-8",
    ) as output:
        json.dump(result, output, ensure_ascii=False, indent=2)
    print(
        f"仅检查，未删除对象。总计 {len(objects)}，过期 {len(result['expired'])}，疑似孤立 {len(result['possible_orphans'])}"
    )


if __name__ == "__main__":
    try:
        main()
    except (
        MigrationError,
        OSError,
        ValueError,
        BotoCoreError,
        ClientError,
        SQLAlchemyError,
    ) as exc:
        raise SystemExit(
            f"只读检查失败（{type(exc).__name__}），请检查配置、数据库版本、对象存储和输出路径"
        ) from None
