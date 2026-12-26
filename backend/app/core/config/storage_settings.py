"""File upload and object storage configuration."""

from __future__ import annotations

from typing import List

from pydantic import Field

from .base import BaseAppSettings


class StorageSettings(BaseAppSettings):
    """Settings for temporary files, S3 endpoints, buckets, and upload limits."""

    TEMP_DIR: str = "./temp"
    STORAGE_ENDPOINT: str = "http://127.0.0.1:9000"
    MINIO_REGION: str = "us-east-1"
    MINIO_PUBLIC_ENDPOINT: str = "http://localhost:3030"
    STORAGE_AI_ENDPOINT: str = "http://localhost:3030"
    STORAGE_ACCESS_KEY: str = Field("", repr=False)
    STORAGE_SECRET_KEY: str = Field("", repr=False)
    STORAGE_READ_TIMEOUT: float = Field(30.0, gt=0)
    STORAGE_PRESIGN_EXPIRES_SECONDS: int = Field(900, ge=60, le=3600)
    STORAGE_MULTIPART_PART_SIZE: int = Field(8 * 1024 * 1024, ge=5 * 1024 * 1024)
    IMAGE_UPLOAD_COMPLETION_LEASE_SECONDS: int = 60
    OBJECT_CLEANUP_DRY_RUN: bool = True
    OBJECT_RETENTION_DAYS: int = Field(default=45, ge=1)
    IMAGE_FILE_BUCKET: str = "medical-image-files"
    USER_AVATAR_BUCKET: str = "medical-user-avatars"

    MAX_FILE_SIZE: int = 100 * 1024 * 1024
    MAX_IMAGE_SIZE: int = 50 * 1024 * 1024

    ALLOWED_IMAGE_TYPES: List[str] = [
        ".jpg",
        ".jpeg",
        ".png",
        ".bmp",
        ".tiff",
        ".dcm",
        ".dicom",
    ]
    ALLOWED_DOCUMENT_TYPES: List[str] = [".pdf", ".doc", ".docx", ".txt"]


storage_settings = StorageSettings()
