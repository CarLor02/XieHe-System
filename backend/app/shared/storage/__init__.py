"""对象存储的进程生命周期和分片签名。"""

from .client import client_config, storage_clients
from .multipart import create_presigned_parts

__all__ = ["client_config", "create_presigned_parts", "storage_clients"]
