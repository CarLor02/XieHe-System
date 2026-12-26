"""按业务桶和签名接收方管理进程内 S3 客户端。"""

from collections.abc import AsyncIterator
from contextlib import AsyncExitStack, asynccontextmanager

import aioboto3
from stellarmesh_objectstorage import AsyncClient, ClientConfig, StorageError

from app.core.config import storage_settings as config


def client_config(bucket: str, *, for_ai: bool = False) -> ClientConfig:
    return ClientConfig(
        bucket=bucket,
        region=config.MINIO_REGION,
        endpoint=config.STORAGE_ENDPOINT,
        presign_endpoint=(
            config.STORAGE_AI_ENDPOINT if for_ai else config.MINIO_PUBLIC_ENDPOINT
        ),
        use_path_style=True,
        read_timeout=config.STORAGE_READ_TIMEOUT,
    )


class StorageClients:
    def __init__(self) -> None:
        self._clients: dict[tuple[str, bool], AsyncClient] = {}

    @asynccontextmanager
    async def open(
        self, *, images: bool = True, avatars: bool = False, ai: bool = False
    ) -> AsyncIterator[None]:
        """每个进程在自己的事件循环内装配一次，关闭前先停止在途任务。"""
        if self._clients:
            raise RuntimeError("对象存储客户端已打开")
        if not config.STORAGE_ACCESS_KEY or not config.STORAGE_SECRET_KEY:
            raise RuntimeError("未配置对象存储应用凭据")
        session = aioboto3.Session(
            aws_access_key_id=config.STORAGE_ACCESS_KEY,
            aws_secret_access_key=config.STORAGE_SECRET_KEY,
        )
        targets = []
        if images:
            targets.append((config.IMAGE_FILE_BUCKET, False))
        if avatars:
            targets.append((config.USER_AVATAR_BUCKET, False))
        if ai:
            targets.append((config.IMAGE_FILE_BUCKET, True))

        async with AsyncExitStack() as stack:
            clients = {}
            for bucket, for_ai in targets:
                sdk = AsyncClient(client_config(bucket, for_ai=for_ai), session=session)
                clients[bucket, for_ai] = await stack.enter_async_context(sdk)
            self._clients = clients
            try:
                yield
            finally:
                self._clients = {}

    def get(self, bucket: str, *, for_ai: bool = False) -> AsyncClient:
        # 仅接受启动时绑定的桶，拒绝根据请求或历史记录动态创建任意桶客户端。
        client = self._clients.get((bucket, for_ai))
        if client is None:
            raise StorageError("未配置对应的对象存储客户端")
        return client


storage_clients = StorageClients()
