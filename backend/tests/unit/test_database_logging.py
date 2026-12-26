"""检查各进程启动后实际使用的同步和异步引擎。"""

import json
import subprocess
import sys

import pytest


@pytest.mark.parametrize(
    ("environment", "debug", "debug_sql", "echo"),
    [
        ("production", "true", "true", False),
        ("development", "true", "false", False),
        ("development", "false", "true", True),
    ],
)
def test_database_logging(
    monkeypatch: pytest.MonkeyPatch,
    environment: str,
    debug: str,
    debug_sql: str,
    echo: bool,
) -> None:
    monkeypatch.setenv("ENVIRONMENT", environment)
    monkeypatch.setenv("DEBUG", debug)
    monkeypatch.setenv("DEBUG_SQL", debug_sql)
    # 引擎在导入时创建，独立进程可以验证启动配置且不污染其他测试的连接池。
    output = subprocess.check_output(
        [
            sys.executable,
            "-c",
            """
import json
from app.shared.database import async_engine, sync_engine

engines = (sync_engine, async_engine.sync_engine)
print(json.dumps([(engine.echo, engine.hide_parameters) for engine in engines]))
""",
        ],
        text=True,
    )
    assert json.loads(output) == [[echo, True], [echo, True]]
