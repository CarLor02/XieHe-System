"""从受信任的 S3 入口读取单次测量的签名影像。"""

from __future__ import annotations

import os
from http.client import HTTPConnection, HTTPException, HTTPSConnection
from urllib.parse import parse_qs, unquote, urlsplit


class ImageDownloadError(Exception):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


def fetch_image_bytes(image_url: str) -> bytes:
    origin = os.environ.get("STORAGE_AI_ENDPOINT", "").rstrip("/")
    bucket = os.environ.get("IMAGE_FILE_BUCKET", "medical-image-files")
    endpoint = urlsplit(origin)
    if (
        endpoint.scheme not in ("http", "https")
        or not endpoint.hostname
        or endpoint.username is not None
        or endpoint.path or endpoint.query or endpoint.fragment
    ):
        raise ImageDownloadError(503, "模型取图地址未配置")

    # 连接目标固定来自部署配置。只转发签名路径和查询串，禁止代理、跳转和跨桶访问。
    try:
        url = urlsplit(image_url)
        params = parse_qs(url.query)
        path = unquote(url.path)
        valid = (
            image_url.isascii()
            and all(32 < ord(c) < 127 for c in image_url)
            and url.scheme == endpoint.scheme
            and url.netloc == endpoint.netloc
            and not url.fragment
            and path.startswith(f"/{bucket}/")
            and not path.endswith("/")
            and not {".", ".."}.intersection(path.split("/"))
            and "\\" not in path
            and params.get("X-Amz-Algorithm") == ["AWS4-HMAC-SHA256"]
            and bool(params.get("X-Amz-Signature"))
        )
    except ValueError:
        valid = False
    if not valid:
        raise ImageDownloadError(400, "仅接受指定影像桶的预签名下载地址")

    connection = HTTPSConnection if endpoint.scheme == "https" else HTTPConnection
    client = connection(endpoint.hostname, endpoint.port, timeout=30)
    try:
        client.request("GET", f"{url.path}?{url.query}", headers={"Host": endpoint.netloc})
        with client.getresponse() as response:
            if response.status == 404:
                raise ImageDownloadError(404, "原图不存在")
            if response.status != 200:
                raise ImageDownloadError(502, "原图下载失败")
            return response.read()
    except (HTTPException, OSError, ValueError) as exc:
        raise ImageDownloadError(502, "原图下载失败") from exc
    finally:
        client.close()
