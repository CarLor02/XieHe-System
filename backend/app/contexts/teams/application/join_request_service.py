"""Join-request application workflows."""

from typing import Any

from app.contexts.teams.domain import JoinRequestStatus

from .ports import TeamJoinRequestRepository


class TeamJoinRequestService:
    def __init__(self, repository: TeamJoinRequestRepository) -> None:
        self._repository = repository

    async def apply_to_team(
        self, team_id: int, user_id: int, message: str | None
    ) -> dict[str, Any]:
        result = await self._repository.apply_to_join(team_id, user_id, message)
        return result.to_json_dict()

    async def list_join_requests(
        self,
        team_id: int,
        reviewer_id: int,
        status: JoinRequestStatus | None,
    ) -> list[dict[str, Any]]:
        return [
            item.to_json_dict()
            for item in await self._repository.list_join_requests(
                team_id, reviewer_id, status
            )
        ]

    async def review_join_request(
        self,
        team_id: int,
        request_id: int,
        reviewer_id: int,
        decision: str,
    ) -> dict[str, Any]:
        result = await self._repository.review_join_request(
            team_id, request_id, reviewer_id, decision
        )
        return result.to_json_dict()

    async def cancel_join_request(
        self, team_id: int, request_id: int, user_id: int
    ) -> dict[str, Any]:
        result = await self._repository.cancel_join_request(
            team_id, request_id, user_id
        )
        return result.to_json_dict()
