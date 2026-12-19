"""跨进程比较的 MySQL DATETIME 使用无时区的 UTC 值。"""

from datetime import datetime, timezone


def utc_now_naive() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)
