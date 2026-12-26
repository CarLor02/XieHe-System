"""使用实际 HTTP 中间件验证日志与响应关联，不连接外部服务。"""

import asyncio
import json
from io import StringIO

import httpx
import pytest

from app.api.v1.endpoints.system.handlers import errors
from app.contexts.access_control.interface.http.v1.dependencies import (
    get_authentication_service,
)
from app.core.system import exceptions
from app.main import app
from app.shared.database import get_db
from app.shared.logging import Logger


async def test_unhandled_failure_logs_once_with_request_id_and_safe_stack(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def unavailable() -> None:
        raise RuntimeError("SQL parameters: private-value")

    stream = StringIO()
    monkeypatch.setattr(exceptions, "logger", Logger(stream=stream, log_format="json"))
    monkeypatch.setattr(
        app, "dependency_overrides", {get_authentication_service: unavailable}
    )
    async with httpx.AsyncClient(app=app, base_url="http://testserver") as client:
        responses = await asyncio.gather(
            *(
                client.post(
                    "/api/v1/auth/login",
                    headers={"X-Request-ID": trace_id},
                    json={"username": "doctor", "password": "private-value"},
                )
                for trace_id in ("first", "second")
            )
        )
    assert all(
        r.status_code == 500 and "private-value" not in r.text for r in responses
    )
    assert [r.headers["X-Request-ID"] for r in responses] == ["first", "second"]
    assert "private-value" not in stream.getvalue()
    events = [json.loads(line) for line in stream.getvalue().splitlines()]
    assert sorted(event["trace_id"] for event in events) == ["first", "second"]
    for event in events:
        assert event["error_type"] == "RuntimeError"
        assert "unavailable" in event["stack_trace"]
        assert event["metadata"]["route"] == "/api/v1/auth/login"


async def test_frontend_error_log_omits_client_message_and_url(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stream = StringIO()
    monkeypatch.setattr(
        errors, "logger", Logger(stream=stream, log_format="json", level="INFO")
    )
    monkeypatch.setattr(errors, "error_storage", [])
    monkeypatch.setattr(app, "dependency_overrides", {get_db: lambda: None})
    async with httpx.AsyncClient(app=app, base_url="http://testserver") as client:
        response = await client.post(
            "/api/v1/errors/report",
            json={
                "message": "private-value",
                "url": "https://example.org/?token=private-value",
                "severity": "critical",
                "type": "network",
                "timestamp": "2026-01-01T00:00:00Z",
                "errorId": "test-error",
                "userId": "private-value",
                "userAgent": "test-client",
            },
        )
    assert response.status_code == 200
    assert "test-error" in stream.getvalue()
    assert "private-value" not in stream.getvalue()
