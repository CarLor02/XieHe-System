"""模型只从指定入口读取已经签名的私有影像。"""

import os
import unittest
from unittest.mock import patch

from shared.infrastructure.object_storage import ImageDownloadError, fetch_image_bytes


@patch.dict(os.environ, {"STORAGE_AI_ENDPOINT": "http://files:3000", "IMAGE_FILE_BUCKET": "images"})
class SignedImageTests(unittest.TestCase):
    signature = "?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Signature=test"

    @patch("shared.infrastructure.object_storage.HTTPConnection")
    def test_download_uses_exact_signed_path_and_does_not_follow_redirects(self, connect):
        client = connect.return_value
        response = client.getresponse.return_value.__enter__.return_value
        response.status = 200
        response.read.return_value = b"image"
        path = "/images/a%20b%2B.png" + self.signature
        self.assertEqual(fetch_image_bytes("http://files:3000" + path), b"image")
        client.request.assert_called_once_with("GET", path, headers={"Host": "files:3000"})
        response.status = 302
        with self.assertRaises(ImageDownloadError) as error:
            fetch_image_bytes("http://files:3000" + path)
        self.assertEqual(error.exception.status_code, 502)
        self.assertNotIn("Signature", str(error.exception))
        self.assertEqual(client.request.call_count, 2)

    @patch("shared.infrastructure.object_storage.HTTPConnection")
    def test_rejects_untrusted_origin_wrong_bucket_and_unsigned_urls(self, connect):
        for url in (
            "http://files:3000/images/a.png",
            "http://elsewhere:3000/images/a.png" + self.signature,
            "http://files:3000@elsewhere/images/a.png" + self.signature,
            "http://files:3000/avatars/a.png" + self.signature,
            "http://files:3000/images/%2e%2e/avatars/a.png" + self.signature,
        ):
            with self.subTest(url=url), self.assertRaises(ImageDownloadError) as error:
                fetch_image_bytes(url)
            self.assertEqual(error.exception.status_code, 400)
        connect.assert_not_called()
