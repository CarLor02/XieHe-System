"""Patient commands and queries."""

from __future__ import annotations

from typing import Any

from app.contexts.patients.domain import PatientListQuery, PatientNotFound

from .ports import PatientRepository


class PatientApplicationService:
    """The single patient use-case boundary used by HTTP adapters."""

    def __init__(self, repository: PatientRepository) -> None:
        self._repository = repository

    async def list_patients(
        self, query: PatientListQuery
    ) -> tuple[list[dict[str, Any]], int]:
        patients, total = await self._repository.list(query)
        return [patient.to_json_dict() for patient in patients], total

    async def get_patient(self, patient_id: int) -> dict[str, Any]:
        patient = await self._repository.get(patient_id)
        if patient is None:
            raise PatientNotFound(patient_id)
        return patient.to_json_dict()

    async def create_patient(
        self, data: dict[str, Any], *, actor_id: int | None
    ) -> dict[str, Any]:
        patient = await self._repository.create(data, actor_id=actor_id)
        return patient.to_json_dict()

    async def update_patient(
        self,
        patient_id: int,
        data: dict[str, Any],
        *,
        actor_id: int | None,
    ) -> dict[str, Any]:
        patient = await self._repository.update(patient_id, data, actor_id=actor_id)
        if patient is None:
            raise PatientNotFound(patient_id)
        return patient.to_json_dict()

    async def delete_patient(self, patient_id: int, *, actor_id: int | None) -> None:
        if not await self._repository.soft_delete(patient_id, actor_id=actor_id):
            raise PatientNotFound(patient_id)
