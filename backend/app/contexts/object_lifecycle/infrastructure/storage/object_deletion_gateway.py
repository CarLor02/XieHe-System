"""物理删除仅由对象生命周期用例触发。"""

from stellarmesh_objectstorage import StorageError

from app.contexts.object_lifecycle.application.errors import ObjectDeletionError
from app.shared.storage import storage_clients


class S3ObjectDeletionGateway:
    async def delete_object(self, *, bucket: str, object_key: str) -> None:
        try:
            await storage_clients.get(bucket).delete(object_key)
        except StorageError as exc:
            raise ObjectDeletionError(str(exc)) from exc
