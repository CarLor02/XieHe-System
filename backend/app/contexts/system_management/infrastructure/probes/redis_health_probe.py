"""Redis state health adapter."""

import time
from datetime import datetime

from app.contexts.system_management.application.dto import (
    ComponentHealth,
    ComponentTestResult,
)
from app.contexts.system_management.domain import HealthStatus
from app.shared.redis import RedisStateClientManager


class RedisHealthProbe:
    name = "redis"

    def __init__(self, state: RedisStateClientManager) -> None:
        self._state = state

    async def check(self) -> ComponentHealth:
        started = time.perf_counter()
        status: HealthStatus = "healthy" if await self._state.ping() else "unhealthy"
        return ComponentHealth(
            name=self.name,
            status=status,
            response_time=(time.perf_counter() - started) * 1000,
            details={"state": status},
            last_check=datetime.now(),
        )

    async def test(self) -> ComponentTestResult:
        state_ok = await self._state.ping()
        return ComponentTestResult(
            component=self.name,
            passed=state_ok,
            details={"state": "ok" if state_ok else "failed"},
        )
