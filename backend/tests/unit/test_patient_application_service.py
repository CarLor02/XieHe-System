from __future__ import annotations

from dataclasses import replace
from datetime import datetime
from unittest.mock import AsyncMock

import pytest

from app.contexts.patients.application import (
    PatientApplicationService,
    PatientArchiveApplicationService,
)
from app.contexts.patients.application.ports import (
    PatientArchiveRepository,
    PatientRepository,
)
from app.contexts.patients.domain import (
    PatientListQuery,
    PatientNotFound,
    PatientSnapshot,
)


def snapshot(patient_id: int = 1) -> PatientSnapshot:
    return PatientSnapshot(
        id=patient_id,
        patient_id=f"P{patient_id}",
        name="测试患者",
        gender="男",
        birth_date=None,
        age=None,
        phone=None,
        email=None,
        address=None,
        emergency_contact_name=None,
        emergency_contact_phone=None,
        id_card=None,
        insurance_number=None,
        status="ACTIVE",
        created_at=datetime(2026, 1, 1),
        updated_at=None,
    )


@pytest.mark.asyncio
async def test_patient_list_and_detail_reflect_updated_record() -> None:
    patient = snapshot()
    updated = replace(patient, name="更新后的姓名")
    repository = AsyncMock(spec=PatientRepository)
    repository.list.side_effect = [([patient], 1), ([updated], 1)]
    repository.get.side_effect = [patient, updated]
    repository.update.return_value = updated
    service = PatientApplicationService(repository)
    query = PatientListQuery()

    assert await service.list_patients(query) == ([patient.to_json_dict()], 1)
    assert await service.get_patient(patient.id) == patient.to_json_dict()

    result = await service.update_patient(
        patient.id, {"name": updated.name}, actor_id=7
    )
    assert result == updated.to_json_dict()
    assert await service.list_patients(query) == ([result], 1)
    assert await service.get_patient(patient.id) == result


@pytest.mark.asyncio
async def test_missing_patient_and_archive_raise_not_found() -> None:
    patients = AsyncMock(spec=PatientRepository)
    patients.get.return_value = None
    archives = AsyncMock(spec=PatientArchiveRepository)
    archives.get_summary.return_value = None
    archives.get_full_archive.return_value = None
    service = PatientApplicationService(patients)
    archive = PatientArchiveApplicationService(archives)

    for read in (
        service.get_patient,
        archive.get_summary,
        archive.get_full_archive,
        archive.export_full_archive,
    ):
        with pytest.raises(PatientNotFound) as error:
            await read(42)
        assert error.value.patient_id == 42
