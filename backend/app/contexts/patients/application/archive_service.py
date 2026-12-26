"""Patient archive reads retained outside the mounted API."""

from __future__ import annotations

from typing import Any

from app.contexts.patients.domain import PatientNotFound

from .ports import PatientArchiveRepository


class PatientArchiveApplicationService:
    """Serve archive reads without making the legacy archive router public."""

    def __init__(self, repository: PatientArchiveRepository) -> None:
        self._repository = repository

    async def get_summary(self, patient_id: int) -> dict[str, Any]:
        result = await self._repository.get_summary(patient_id)
        if result is None:
            raise PatientNotFound(patient_id)
        return result

    async def get_full_archive(self, patient_id: int) -> dict[str, Any]:
        result = await self._repository.get_full_archive(patient_id)
        if result is None:
            raise PatientNotFound(patient_id)
        return result

    async def export_full_archive(self, patient_id: int) -> dict[str, Any]:
        return await self.get_full_archive(patient_id)
