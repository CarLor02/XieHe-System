"""Team lifecycle commands."""

from typing import Any

from .ports import TeamManagementRepository


class TeamManagementService:
    def __init__(self, repository: TeamManagementRepository) -> None:
        self._repository = repository

    async def create_team(
        self, creator_id: int, data: dict[str, Any]
    ) -> dict[str, Any]:
        result = await self._repository.create(creator_id, data)
        return result.to_json_dict()

    async def update_team(
        self, team_id: int, operator_id: int, data: dict[str, Any]
    ) -> dict[str, Any]:
        result = await self._repository.update(team_id, operator_id, data)
        return result.to_json_dict()
