#!/usr/bin/env python3
"""Copy legacy local upload files into MinIO using the S3 SDK.

Run after `alembic upgrade head`. The Alembic migration strips the old
`completed/` prefix into `image_files.object_key`; this script therefore looks
for local files at `<uploads-dir>/completed/<object_key>` first.
"""

from __future__ import annotations

import argparse
import os
import shutil
from contextlib import ExitStack
from pathlib import Path

import boto3
from sqlalchemy import create_engine, text
from stellarmesh_objectstorage import Client, ClientConfig


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Migrate local uploads to MinIO")
    parser.add_argument(
        "--database-url",
        default=os.getenv("DATABASE_URL"),
        required=not os.getenv("DATABASE_URL"),
    )
    parser.add_argument(
        "--uploads-dir", default=os.getenv("LEGACY_UPLOADS_DIR", "/app/uploads")
    )
    parser.add_argument("--backup-dir", required=True)
    parser.add_argument(
        "--endpoint", default=os.getenv("STORAGE_ENDPOINT", "http://minio:9000")
    )
    parser.add_argument(
        "--bucket", default=os.getenv("IMAGE_FILE_BUCKET", "medical-image-files")
    )
    parser.add_argument("--dry-run", action="store_true")
    return parser.parse_args()


def backup_uploads(uploads_dir: Path, backup_dir: Path, dry_run: bool) -> None:
    source = uploads_dir / "completed"
    target = backup_dir / "completed"
    if not source.exists():
        raise FileNotFoundError(f"legacy completed directory not found: {source}")
    if dry_run:
        print(f"[dry-run] would backup {source} -> {target}")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        print(f"backup already exists, keeping: {target}")
        return
    shutil.copytree(source, target)
    print(f"backup created: {target}")


def find_local_file(uploads_dir: Path, object_key: str) -> Path | None:
    candidates = [
        uploads_dir / "completed" / object_key,
        uploads_dir / object_key,
    ]
    for candidate in candidates:
        if candidate.exists() and candidate.is_file():
            return candidate
    return None


def main() -> int:
    args = parse_args()
    uploads_dir = Path(args.uploads_dir)
    backup_dir = Path(args.backup_dir)
    backup_uploads(uploads_dir, backup_dir, args.dry_run)

    engine = create_engine(args.database_url)
    with engine.begin() as conn, ExitStack() as stack:
        clients: dict[str, Client] = {}
        rows = (
            conn.execute(
                text(
                    """
                SELECT id, object_key, storage_bucket, storage_etag
                FROM image_files
                WHERE is_deleted = 0
                ORDER BY id
                """
                )
            )
            .mappings()
            .all()
        )

        migrated = 0
        missing = 0
        for row in rows:
            object_key = row["object_key"]
            bucket = row["storage_bucket"] or args.bucket
            file_path = find_local_file(uploads_dir, object_key)
            if not file_path:
                missing += 1
                print(f"[missing] image_files.id={row['id']} object_key={object_key}")
                continue

            if args.dry_run:
                print(f"[dry-run] would upload {file_path} -> {bucket}/{object_key}")
                continue

            if bucket not in clients:
                config = ClientConfig(
                    bucket=bucket,
                    region=os.getenv("MINIO_REGION", "us-east-1"),
                    endpoint=args.endpoint,
                    use_path_style=True,
                    read_timeout=300,
                )
                session = boto3.Session(
                    aws_access_key_id=os.environ["STORAGE_ACCESS_KEY"],
                    aws_secret_access_key=os.environ["STORAGE_SECRET_KEY"],
                )
                clients[bucket] = stack.enter_context(Client(config, session=session))
            result = clients[bucket].upload_file(
                object_key, file_path, content_type="application/octet-stream"
            )
            conn.execute(
                text(
                    """
                    UPDATE image_files
                    SET storage_bucket = :bucket,
                        storage_etag = :etag
                    WHERE id = :id
                    """
                ),
                {
                    "bucket": bucket,
                    "etag": result.etag.strip('"') if result.etag else None,
                    "id": row["id"],
                },
            )
            migrated += 1
            print(f"[ok] image_files.id={row['id']} -> {bucket}/{object_key}")

    print(f"done: migrated={migrated}, missing={missing}, dry_run={args.dry_run}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
