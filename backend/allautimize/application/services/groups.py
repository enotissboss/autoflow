"""Groups: members with roles, invite links, passing the ownership, deleting with the archive.

Rights: only the owner invites, changes roles, removes members, renames and deletes the group;
anybody may leave except the owner (he passes the ownership first). Joining and offers of the
ownership are told through the login bot; a notification never breaks the action.
"""

import hashlib
import secrets
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

from allautimize.application.clients.login_bot import LoginBotNotifier
from allautimize.application.collab.signals import CollabSignals
from allautimize.application.models.db.archive import AddAuditCommand, AuditEntry
from allautimize.application.models.db.groups import (
    Group,
    GroupInvite,
    GroupMember,
    GroupRole,
    InvitePreview,
)
from allautimize.application.models.db.users import User, sees_all
from allautimize.application.repositories.postgresql.archive import AuditRepository
from allautimize.application.repositories.postgresql.groups import GroupRepository
from allautimize.application.repositories.postgresql.users import UserRepository
from allautimize.application.services.access import AccessService, Need
from allautimize.core.logger import get_logger
from allautimize.core.models.exceptions.base import ConflictError, ValidationFailedError
from allautimize.core.models.exceptions.repository import EmptyResult
from allautimize.core.settings import settings

__all__ = ["GroupService", "INVITE_DAYS", "hash_token"]

logger = get_logger(__name__)

#: int: An invite works this many days (or until revoked / used up).
INVITE_DAYS = 7


def hash_token(token: str) -> str:
    """Hash of an invite token: only it is stored."""
    return hashlib.sha256(token.encode()).hexdigest()


def _site() -> str:
    origins = settings.AUTH.ALLOWED_ORIGINS
    return origins[0].rstrip("/") if origins else ""


_ROLE_NAMES = {
    GroupRole.OWNER: "владелец",
    GroupRole.EDITOR: "редактор",
    GroupRole.VIEWER: "наблюдатель",
}


class GroupService:
    """Actions with groups. Every one checks the role through ``AccessService``."""

    def __init__(
        self,
        groups: GroupRepository,
        users: UserRepository,
        audit: AuditRepository,
        access: AccessService,
        notifier: LoginBotNotifier,
        signals: CollabSignals,
    ) -> None:
        """Init service.

        Args:
            groups: Groups repository.
            users: Users repository (whom to notify).
            audit: Journal of actions.
            access: Roles of users.
            notifier: Login bot for notifications.
            signals: Open editors of the group re-check roles at once.
        """
        self._groups = groups
        self._users = users
        self._audit = audit
        self._access = access
        self._notifier = notifier
        self._signals = signals

    # ── groups ──

    async def list_mine(self, user: User) -> list[Group]:
        """Groups the user is in; in admin mode — all groups (not a member's ones marked)."""
        if sees_all(user):
            return await self._groups.list_all(user.id)
        return await self._groups.list_for_user(user.id)

    async def create(self, user: User, name: str, description: str) -> Group:
        """Create a group; the user becomes its owner.

        Raises:
            GroupLimitError: The user is in the most groups (409).
        """
        group = await self._groups.create_group(user.id, name.strip(), description.strip())
        await self._log(user, "group.create", group.id, "group", group.id, {"name": group.name})
        return group

    async def get(self, user: User, group_id: UUID) -> tuple[Group, list[GroupMember]]:
        """A group with its members.

        Raises:
            EmptyResult: No such group for the user (404).
        """
        group = await self._access.group(user, group_id, Need.READ)
        return group, await self._groups.members(group_id)

    async def update(
        self,
        user: User,
        group_id: UUID,
        name: str | None,
        description: str | None,
        notify_publish: bool | None,
    ) -> Group:
        """Rename, change the description or notifications (owner)."""
        await self._access.group(user, group_id, Need.OWN)
        await self._groups.update_group(
            group_id,
            name.strip() if name is not None else None,
            description.strip() if description is not None else None,
            notify_publish,
        )
        return await self._access.group(user, group_id, Need.OWN)

    async def delete(self, user: User, group_id: UUID, confirm_name: str) -> None:
        """Delete the group (owner): schemas go to the archive, history and credentials go.

        Raises:
            ValidationFailedError: The typed name differs (422).
            GroupHasActiveError: An automation of the group is switched on (409).
        """
        group = await self._access.group(user, group_id, Need.OWN)
        if confirm_name.strip() != group.name:
            raise ValidationFailedError(
                [{"loc": ["body", "name"], "msg": "Название не совпадает", "type": "value_error"}],
                "Введите название группы точно, чтобы удалить её.",
            )
        deleted = await self._groups.delete_to_archive(group_id, user.id)
        for automation_id in deleted:
            await self._signals.automation_deleted(automation_id)
        await self._log(
            user,
            "group.delete",
            None,
            "group",
            group_id,
            {"name": group.name, "automations": len(deleted)},
        )
        logger.info(
            "Group deleted, schemas archived.",
            extra={"context": {"group_id": str(group_id), "automations": len(deleted)}},
        )

    # ── members ──

    async def set_role(self, user: User, group_id: UUID, member_id: UUID, role: GroupRole) -> None:
        """Change the role of a member (owner); the owner role is passed only by the transfer.

        Raises:
            ConflictError: Making somebody the owner this way (409).
            EmptyResult: No such member (404).
        """
        await self._access.group(user, group_id, Need.OWN)
        if role == GroupRole.OWNER:
            raise ConflictError("Владельца меняют передачей владения.")
        await self._groups.set_role(group_id, member_id, role)
        await self._signals.members_changed(group_id, member_id)
        await self._log(user, "member.role", group_id, "user", member_id, {"role": role.value})

    async def remove_member(self, user: User, group_id: UUID, member_id: UUID) -> None:
        """Exclude a member (owner) or leave the group (oneself).

        Raises:
            ConflictError: The owner leaves without passing the ownership (409).
            EmptyResult: No such member (404).
        """
        if member_id == user.id:
            group = await self._access.group(user, group_id, Need.READ)
            if group.my_role == GroupRole.OWNER:
                raise ConflictError("Владелец не может выйти — сначала передайте владение.")
            await self._groups.remove_member(group_id, member_id)
            await self._signals.members_changed(group_id, member_id)
            await self._log(user, "member.leave", group_id, "user", member_id)
            return
        await self._access.group(user, group_id, Need.OWN)
        await self._groups.remove_member(group_id, member_id)
        await self._signals.members_changed(group_id, member_id)
        await self._log(user, "member.remove", group_id, "user", member_id)

    # ── invites ──

    async def create_invite(
        self, user: User, group_id: UUID, role: GroupRole, max_uses: int
    ) -> tuple[GroupInvite, str]:
        """A new invite link (owner). The token is returned once and is not stored.

        Raises:
            ConflictError: Inviting an owner (409).
        """
        await self._access.group(user, group_id, Need.OWN)
        if role == GroupRole.OWNER:
            raise ConflictError("Пригласить можно редактором или наблюдателем.")
        token = secrets.token_urlsafe(24)
        invite = await self._groups.create_invite(
            group_id,
            hash_token(token),
            role,
            max_uses,
            datetime.now(UTC) + timedelta(days=INVITE_DAYS),
            user.id,
        )
        await self._log(user, "invite.create", group_id, "invite", invite.id, {"role": role.value})
        return invite, token

    async def invites(self, user: User, group_id: UUID) -> list[GroupInvite]:
        """Working invites (owner)."""
        await self._access.group(user, group_id, Need.OWN)
        return await self._groups.invites(group_id)

    async def revoke_invite(self, user: User, group_id: UUID, invite_id: UUID) -> None:
        """Revoke an invite (owner)."""
        await self._access.group(user, group_id, Need.OWN)
        await self._groups.revoke_invite(group_id, invite_id)
        await self._log(user, "invite.revoke", group_id, "invite", invite_id)

    async def preview_invite(self, token: str) -> InvitePreview:
        """What the link invites to.

        Raises:
            EmptyResult: No such link (404).
        """
        return await self._groups.preview_invite(hash_token(token))

    async def accept_invite(self, user: User, token: str) -> Group:
        """Join the group by the link; the owner is told by the login bot.

        Raises:
            EmptyResult: No such link (404).
            InviteInvalidError, AlreadyMemberError, MemberLimitError, GroupLimitError (409).
        """
        group_id, role = await self._groups.accept_invite(hash_token(token), user.id)
        group = await self._groups.get(group_id, user.id)
        await self._log(user, "member.join", group_id, "user", user.id, {"role": role.value})
        await self._tell(
            group.owner_id,
            f"👥 {user.name} вступил(а) в группу «{group.name}» как {_ROLE_NAMES[role]}.",
        )
        return group

    # ── ownership ──

    async def offer_owner(self, user: User, group_id: UUID, member_id: UUID | None) -> Group:
        """Offer the ownership to a member (owner); ``None`` cancels the offer.

        Raises:
            EmptyResult: No such member (404).
            ConflictError: Offering it to oneself (409).
        """
        group = await self._access.group(user, group_id, Need.OWN)
        if member_id is not None:
            if member_id == user.id:
                raise ConflictError("Вы уже владелец.")
            if await self._groups.role_of(group_id, member_id) is None:
                raise EmptyResult
        await self._groups.offer_owner(group_id, member_id)
        if member_id is not None:
            await self._log(user, "owner.offer", group_id, "user", member_id)
            await self._tell(
                member_id,
                f"👑 {user.name} предлагает вам стать владельцем группы «{group.name}». "
                f"Вместе с владением к вам перейдут подключения группы. "
                f"Принять: {_site()}/groups/{group_id}",
            )
        return await self._access.group(user, group_id, Need.OWN)

    async def accept_owner(self, user: User, group_id: UUID) -> Group:
        """Take the offered ownership (with the credentials of the group).

        Raises:
            EmptyResult: Nothing was offered to the user (404).
        """
        await self._access.group(user, group_id, Need.READ)
        old_owner = await self._groups.accept_owner(group_id, user.id)
        await self._signals.members_changed(group_id)
        group = await self._access.group(user, group_id, Need.OWN)
        await self._log(user, "owner.transfer", group_id, "user", user.id, {"from": str(old_owner)})
        await self._tell(old_owner, f"👑 {user.name} принял(а) владение группой «{group.name}».")
        return group

    async def ask_credential(self, user: User, group_id: UUID, type_: str, comment: str) -> None:
        """An editor asks the owner to add a credential: a message with a link to the wizard.

        Raises:
            EmptyResult: Not a member (404).
            ForbiddenError: A viewer (403).
        """
        group = await self._access.group(user, group_id, Need.EDIT)
        text = f"🔑 {user.name} просит добавить подключение «{type_}» в группу «{group.name}»."
        if comment.strip():
            text += f"\n«{comment.strip()}»"
        text += f"\nДобавить: {_site()}/credentials?group={group_id}&new={type_}"
        await self._tell(group.owner_id, text)
        await self._log(user, "credential.request", group_id, "group", group_id, {"type": type_})

    async def audit(
        self, user: User, group_id: UUID, limit: int, offset: int
    ) -> tuple[list[AuditEntry], int]:
        """Journal of the group (owner; an admin too).

        Raises:
            ForbiddenError: Not the owner (403).
        """
        if not sees_all(user):
            await self._access.group(user, group_id, Need.OWN)
        else:
            await self._access.group(user, group_id, Need.READ)
        return await self._audit.list_page(group_id, limit, offset)

    async def force_owner(self, admin: User, group_id: UUID, user_id: UUID) -> Group:
        """An admin appoints a new owner after the old one was blocked (credentials do not pass).

        Raises:
            ConflictError: The owner is not blocked (409).
            EmptyResult: No such group or member (404).
        """
        group = await self._groups.get(group_id, None)
        if group.owner_status != "blocked":
            raise ConflictError("Владелец не заблокирован — владение передаёт он сам.")
        await self._groups.force_owner(group_id, user_id)
        await self._signals.members_changed(group_id)
        await self._log(
            admin, "owner.appoint", group_id, "user", user_id, {"from": str(group.owner_id)}
        )
        await self._tell(
            user_id,
            f"👑 Администратор назначил вас владельцем группы «{group.name}». "
            "Подключения прежнего владельца удалены — добавьте свои.",
        )
        return await self._groups.get(group_id, admin.id)

    # ── helpers ──

    async def _log(
        self,
        user: User,
        action: str,
        group_id: UUID | None,
        object_type: str,
        object_id: UUID,
        details: dict[str, Any] | None = None,
    ) -> None:
        await self._audit.add(
            AddAuditCommand(
                actor_id=user.id,
                action=action,
                object_type=object_type,
                object_id=str(object_id),
                group_id=group_id,
                details=details or {},
            )
        )

    async def _tell(self, user_id: UUID, text: str) -> None:
        try:
            recipient = await self._users.get(user_id)
        except EmptyResult:
            return
        await self._notifier.send(recipient.telegram_id, text)
