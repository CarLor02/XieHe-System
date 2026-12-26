import json
from io import StringIO

import pytest

from app.core.system.request_context import request_id_var
from app.shared.logging import Logger, LogLevel


def test_json_event_preserves_source_context_and_redacts_nested_metadata() -> None:
    stream = StringIO()
    log = Logger(service="ai-worker", level="INFO", log_format="json", stream=stream)
    token = request_id_var.set("request-123")
    try:
        assert not log.emit_event(LogLevel.DEBUG, message="忽略")
        assert log.emit_event(
            LogLevel.ERROR,
            message="处理失败\n请重试",
            metadata={
                "task_id": 42,
                "credentials": {"token": "secret"},
                "patient_name": "test",
            },
        )
    finally:
        request_id_var.reset(token)

    [line] = stream.getvalue().splitlines()
    event = json.loads(line)
    assert event["level"] == "ERROR"
    assert event["msg"] == "处理失败\n请重试"
    assert event["service"] == "ai-worker"
    assert event["source"]["file"] == __file__
    assert event["trace_id"] == "request-123"
    assert event["metadata"] == {
        "task_id": 42,
        "credentials": {"token": "[REDACTED]"},
        "patient_name": "[REDACTED]",
    }


def test_pretty_output_and_explicit_trace_id() -> None:
    stream = StringIO()
    log = Logger(log_format="pretty", level="DEBUG", stream=stream)
    log.emit_event(LogLevel.DEBUG, message="开始处理", trace_id="task-123")
    assert "开始处理" in stream.getvalue()
    assert "task-123" in stream.getvalue()


def test_emit_event_requires_log_level_enum() -> None:
    with pytest.raises(TypeError):
        Logger().emit_event("INFO", message="test")  # type: ignore[arg-type]
