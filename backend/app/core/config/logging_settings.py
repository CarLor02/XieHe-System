"""应用日志输出配置，文件保留策略由容器运行时负责。"""

from typing import Literal

from .base import BaseAppSettings


class LoggingSettings(BaseAppSettings):
    LOG_LEVEL: Literal["DEBUG", "INFO", "WARNING", "ERROR"] = "INFO"
    LOG_FORMAT: Literal["json", "pretty"] = "json"


logging_settings = LoggingSettings()
