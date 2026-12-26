"""Team discovery and membership queries."""

from typing import Any

from app.contexts.teams.domain import TeamSearchQuery

from .ports import TeamQueryRepository


class TeamQueryService:
    def __init__(self, repository: TeamQueryRepository) -> None:
        self._repository = repository

    async def search_teams(
        self, keyword: str | None, current_user_id: int, limit: int
    ) -> list[dict[str, Any]]:
        query = TeamSearchQuery(keyword, current_user_id, limit)
        items = await self._repository.search(query)
        return [item.to_json_dict() for item in items]

    async def list_user_teams(self, user_id: int) -> list[dict[str, Any]]:
        items = await self._repository.list_for_user(user_id)
        return [item.to_json_dict() for item in items]

    async def get_team_members(self, team_id: int, viewer_id: int) -> dict[str, Any]:
        result = await self._repository.get_members(team_id, viewer_id)
        return result.to_json_dict()
