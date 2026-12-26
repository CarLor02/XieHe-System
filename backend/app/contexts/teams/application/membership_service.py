"""Team membership mutation workflows."""

from .ports import TeamMembershipRepository


class TeamMembershipService:
    def __init__(self, repository: TeamMembershipRepository) -> None:
        self._repository = repository

    async def update_member_role(
        self,
        team_id: int,
        operator_id: int,
        target_user_id: int,
        role: str,
    ) -> None:
        await self._repository.update_member_role(
            team_id, operator_id, target_user_id, role
        )

    async def remove_member(
        self, team_id: int, operator_id: int, target_user_id: int
    ) -> None:
        await self._repository.remove_member(team_id, operator_id, target_user_id)
