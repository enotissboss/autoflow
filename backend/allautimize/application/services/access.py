"""Who may do what with automations and groups (ТЗ «многопользовательский режим»).

Every handle asks here before changing anything. A personal automation: its owner is
``owner``. A group automation: the role of the user in the group. Not visible → 404
(another person's group is not even shown to exist); visible but the role is too low → 403.
An admin in admin mode sees everything and acts on another person's automations as an editor
(ТЗ «удобство», п. 2); without the mode he is an ordinary user.
"""

from enum import IntEnum
from uuid import UUID

from allautimize.application.models.db.automations import Automation
from allautimize.application.models.db.groups import Group, GroupRole
from allautimize.application.models.db.users import User, sees_all
from allautimize.application.repositories.postgresql.automations import AutomationRepository
from allautimize.application.repositories.postgresql.groups import GroupRepository
from allautimize.core.models.exceptions.base import ForbiddenError
from allautimize.core.models.exceptions.repository import EmptyResult

__all__ = ["AccessService", "Need", "can"]


class Need(IntEnum):
    """What the action needs."""

    READ = 1
    EDIT = 2
    OWN = 3


_RANK = {GroupRole.VIEWER: Need.READ, GroupRole.EDITOR: Need.EDIT, GroupRole.OWNER: Need.OWN}

_DENIED = {
    Need.EDIT: "Вы наблюдатель в этой группе — можно только смотреть.",
    Need.OWN: "Это может только владелец группы.",
}


def can(role: GroupRole | None, need: Need) -> bool:
    """The role is enough for the action."""
    return role is not None and _RANK[role] >= need


class AccessService:
    """Roles of a user on automations and groups."""

    def __init__(self, automations: AutomationRepository, groups: GroupRepository) -> None:
        """Init service.

        Args:
            automations: Automations repository.
            groups: Groups repository.
        """
        self._automations = automations
        self._groups = groups

    @staticmethod
    def scope(user: User) -> UUID | None:
        """Visibility filter: ``None`` — an admin in admin mode sees everything."""
        return None if sees_all(user) else user.id

    async def automation(self, user: User, automation_id: UUID, need: Need) -> Automation:
        """The automation with ``my_role`` of the user, if the role is enough.

        Raises:
            EmptyResult: Not visible to the user (404).
            ForbiddenError: The role is too low (403).
        """
        row = await self._automations.get(automation_id, self.scope(user))
        if need == Need.OWN and sees_all(user) and not self._own(user, row):
            # Админ в режиме админа может и удалить чужую (схема — в архив), но не больше редактора.
            return await self.with_role(user, row, Need.EDIT)
        return await self.with_role(user, row, need)

    @staticmethod
    def _own(user: User, row: Automation) -> bool:
        return row.group_id is None and row.owner_id == user.id

    async def with_role(self, user: User, row: Automation, need: Need = Need.READ) -> Automation:
        """Set ``my_role`` on a visible automation and check it.

        Raises:
            ForbiddenError: The role is too low (403).
        """
        role = await self._role_on(user, row)
        if not can(role, need):
            raise ForbiddenError(_DENIED[need])
        return row.model_copy(update={"my_role": role.value})

    async def with_roles(self, user: User, rows: list[Automation]) -> list[Automation]:
        """Set ``my_role`` on visible automations (one query for all groups)."""
        roles = await self._groups.roles_of(user.id)
        result = []
        for row in rows:
            if row.group_id is None:
                role = GroupRole.OWNER if row.owner_id == user.id else GroupRole.EDITOR
            else:
                role = roles.get(row.group_id) or GroupRole.EDITOR  # admin mode: as an editor
            result.append(row.model_copy(update={"my_role": role.value}))
        return result

    async def group(self, user: User, group_id: UUID, need: Need) -> Group:
        """The group with ``my_role`` of the user, if the role is enough.

        Raises:
            EmptyResult: No such group, or the user is not in it (404).
            ForbiddenError: The role is too low (403).
        """
        row = await self._groups.get(group_id, user.id)
        role = row.my_role
        if role is None:
            if not sees_all(user):
                raise EmptyResult
            role = GroupRole.EDITOR  # режим админа: в чужой группе — как редактор
            row = row.model_copy(update={"is_member": False})
        if not can(role, need):
            raise ForbiddenError(_DENIED[need])
        return row.model_copy(update={"my_role": role})

    async def _role_on(self, user: User, row: Automation) -> GroupRole:
        if row.group_id is None:
            # Видна личная: своя — владелец; чужая (режим админа) — как редактор.
            return GroupRole.OWNER if row.owner_id == user.id else GroupRole.EDITOR
        role = await self._groups.role_of(row.group_id, user.id)
        return role or GroupRole.EDITOR  # видна, но не участник: режим админа
