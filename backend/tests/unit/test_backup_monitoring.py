"""以本机 HTTP 接收端验证备份状态上报，不需要真实凭据或备份库。"""

import subprocess
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from urllib.parse import parse_qs, urlsplit

import pytest

from scripts.online_backup.__main__ import push_status
from scripts.online_backup.vault import Failure


@pytest.fixture
def receiver(tmp_path):
    calls = []
    replies: list[bytes] = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            calls.append(urlsplit(self.path))
            self.send_response_only(200)
            self.end_headers()
            self.wfile.write(replies.pop(0) if replies else b'{"ok":true}')

    with HTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, args=(0.02,))
        thread.start()
        try:
            env = tmp_path / "backup.env"
            env.write_text(
                f"BACKUP_ROOT={tmp_path / 'unmounted'}\n"
                f"KUMA_PUSH_URL='http://localhost:{server.server_port}/api/push/demo?status=up&msg=ignored'\n"
            )
            env.chmod(0o600)
            yield env, calls, replies
        finally:
            server.shutdown()
            thread.join()


def test_missing_mount_reports_down_only_when_requested(receiver):
    env, calls, _ = receiver
    command = [
        sys.executable,
        "-m",
        "scripts.online_backup",
        "--env-file",
        str(env),
        "status",
    ]
    for extra, expected_requests in (([], 0), (["--push"], 1)):
        result = subprocess.run(command + extra, capture_output=True, text=True)
        assert result.returncode != 0
        assert "/api/push/" not in result.stdout + result.stderr
        assert len(calls) == expected_requests
    assert calls[0].path == "/api/push/demo"
    assert parse_qs(calls[0].query) == {"status": ["down"], "msg": ["backup_failed"]}


def test_push_requires_positive_acknowledgement(receiver):
    env, calls, replies = receiver
    replies.append(b'{"ok":false,"msg":"ignored"}')
    with pytest.raises(Failure):
        push_status(env, healthy=True)
    push_status(env, healthy=True)
    assert parse_qs(calls[-1].query) == {"status": ["up"], "msg": ["backup_ok"]}


def test_push_requires_private_config_and_loopback_address(receiver):
    env, calls, _ = receiver
    env.chmod(0o644)
    with pytest.raises(Failure):
        push_status(env, healthy=True)
    env.chmod(0o600)
    env.write_text(env.read_text().replace("localhost", "example.invalid"))
    with pytest.raises(Failure):
        push_status(env, healthy=True)
    assert not calls
