"""通过标准库将应用日志写到标准输出。"""

from __future__ import annotations

import logging
import sys
import traceback
from enum import Enum
from typing import Literal, TextIO

from stellarmesh_logging import JSONFormatter, PrettyFormatter

from app.core.config import app_settings, logging_settings
from app.core.system.request_context import get_request_id


class LogLevel(str, Enum):
    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    AUDIT = "AUDIT"


class Logger:
    def __init__(
        self,
        *,
        service: str = "backend",
        environment: str = app_settings.ENVIRONMENT,
        level: str = logging_settings.LOG_LEVEL,
        log_format: Literal["json", "pretty"] = logging_settings.LOG_FORMAT,
        stream: TextIO | None = None,
    ) -> None:
        self.service = service
        formatter = JSONFormatter if log_format == "json" else PrettyFormatter
        handler = logging.StreamHandler(stream if stream is not None else sys.stdout)
        handler.setFormatter(
            formatter(
                static_fields={"environment": environment},
                include_source=True,
                extra_sensitive_keys=(
                    "patient_name",
                    "real_name",
                    "id_card",
                    "phone",
                    "medical_record_number",
                    "session_id",
                    "confirm_password",
                    "presigned_url",
                ),
            )
        )
        # 使用独立实例，避免重复注册 Handler 或向 Uvicorn 的根日志传播。
        self._logger = logging.Logger("medical_backend", level=level)
        self._logger.addHandler(handler)

    def emit_event(
        self,
        level: LogLevel,
        *,
        message: str,
        metadata: dict[str, object] | None = None,
        trace_id: str | None = None,
        error: BaseException | None = None,
    ) -> bool:
        """返回事件是否通过级别过滤，不承诺已持久化。"""
        if not isinstance(level, LogLevel):
            raise TypeError("level must be a LogLevel")

        # 审计是事件类别，沿用 INFO 的过滤规则，不为整个进程注册自定义级别。
        severity = (
            logging.INFO
            if level is LogLevel.AUDIT
            else logging.getLevelName(level.value)
        )
        if not self._logger.isEnabledFor(severity):
            return False
        fields: dict[str, object] = {
            "service": self.service,
            "trace_id": trace_id or get_request_id() or "",
        }
        if level is LogLevel.AUDIT:
            fields["event_kind"] = "audit"
        if error is not None:
            # 数据库异常可能携带 SQL 参数，SDK 不会清洗异常正文、源码和异常链。
            # 只投影异常类型与栈帧位置，避免在容器日志里重现请求内容。
            fields["error_type"] = type(error).__name__
            if severity >= logging.ERROR:
                fields["stack_trace"] = "\n".join(
                    f"{frame.filename}:{frame.lineno} in {frame.name}"
                    for frame in traceback.extract_tb(error.__traceback__, limit=-24)
                )
        if metadata:
            fields["metadata"] = metadata
        self._logger.log(severity, message, extra=fields, stacklevel=2)
        return True


logger = Logger()
