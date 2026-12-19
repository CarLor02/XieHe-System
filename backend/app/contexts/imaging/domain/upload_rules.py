"""影像上传文件名、类型和对象键规则。"""

from pathlib import Path
from uuid import UUID

ALLOWED_UPLOAD_EXTENSIONS = {
    ".dcm",
    ".dicom",
    ".jpg",
    ".jpeg",
    ".png",
    ".tiff",
    ".tif",
}
ALLOWED_UPLOAD_MIME_TYPES = {
    "application/dicom",
    "application/octet-stream",
    "image/jpeg",
    "image/png",
    "image/tiff",
    "image/x-tiff",
}


def validate_upload_file(filename: str, mime_type: str) -> None:
    if Path(filename).suffix.lower() not in ALLOWED_UPLOAD_EXTENSIONS:
        raise ValueError("不支持的文件扩展名")
    if mime_type not in ALLOWED_UPLOAD_MIME_TYPES:
        raise ValueError("不支持的文件类型")


def build_storage_object_key(file_uuid: str, content_uuid: UUID, filename: str) -> str:
    extension = Path(filename).suffix.lower()
    if extension not in ALLOWED_UPLOAD_EXTENSIONS:
        raise ValueError("不支持的文件扩展名")
    return f"{file_uuid}/originals/{content_uuid}{extension}"
