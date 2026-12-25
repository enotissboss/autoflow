"""Repository of groups, their members and invites (ТЗ «многопользовательский режим»)."""

from datetime import datetime
from uuid import UUID

import asyncpg

from allautimize.application.models.db.groups import (
    MAX_GROUPS,
    MAX_MEMBERS,
    Group,
    GroupInvite,
    GroupMember,
    GroupRole,
    InvitePreview,
)
from allautimize.application.repositories.postgresql.base_repository import BaseRepository
from allautimize.application.repositories.postgresql.handlers.handle_exception import (
    handle_exception,
)
from allautimize.core.models.exceptions.base import ConflictError
from allautimize.core.models.exceptions.repository import EmptyResult

__all__ = [
    "GroupRepository",
    "GroupLimitError",
    "MemberLimitError",
    "InviteInvalidError",
    "AlreadyMemberError",
    "GroupHasActiveError",
]


class GroupLimitError(ConflictError):
    """The person is already in the most groups."""

    message = f"Можно состоять не больше чем в {MAX_GROUPS} группах."


class MemberLimitError(ConflictError):
    """The group is full."""

    message = f"В группе уже {MAX_MEMBERS} участников — больше нельзя."


class InviteInvalidError(ConflictError):
    """The link was revoked, expired or used up."""

    message = "Ссылка-приглашение больше не действует. Попросите владельца группы новую."


class AlreadyMemberError(ConflictError):
    """The person is in the group already."""

    message = "Вы уже состоите в этой группе."


class GroupHasActiveError(ConflictError):
    """A group with switched-on automations cannot be deleted."""

    message = "В группе есть включённые автоматизации — сначала выключите их."


_GROUP_COLUMNS = """
    g.id, g.name, g.description, g.owner_id, o.name AS owner_name, o.status AS owner_status,
    g.pending_owner_id,
    g.notify_publish, g.created_at, g.updated_at,
    (SELECT count(*) FROM group_members c WHERE c.group_id = g.id) AS members_count
"""

_INVITE_COLUMNS = (
    "i.id, i.group_id, i.role, i.max_uses, i.uses, i.expires_at, i.revoked_at, i.created_at"
)

#: str: The invite still works.
_INVITE_VALID = "i.revoked_at IS NULL AND i.expires_at > now() AND i.uses < i.max_uses"


class GroupRepository(BaseRepository):
    """Groups. Rights are checked by ``AccessService``, here only data and limits."""

    # ── groups ──

    @handle_exception
    async def create_group(self, owner_id: UUID, name: str, description: str) -> Group:
        """Create a group; its creator is the owner.

        Raises:
            GroupLimitError: The creator is in the most groups already.
        """
        async with self.session_factory() as conn, conn.transaction():
            await conn.execute("SELECT 1 FROM users WHERE id = $1 FOR UPDATE", owner_id)
            if await self._groups_of(conn, owner_id) >= MAX_GROUPS:
                raise GroupLimitError
            group_id = await conn.fetchval(
                "INSERT INTO groups (name, description, owner_id) VALUES ($1, $2, $3) RETURNING id",
                name,
                description,
                owner_id,
            )
            await conn.execute(
                "INSERT INTO group_members (group_id, user_id, role) VALUES ($1, $2, 'owner')",
                group_id,
                owner_id,
            )
        return await self.get(group_id, owner_id)

    @handle_exception
    async def get(self, group_id: UUID, user_id: UUID | None) -> Group:
        """A group with the role of ``user_id`` in it.

        Raises:
            EmptyResult: No such group.
        """
        query = f"""
            SELECT {_GROUP_COLUMNS},
                   (SELECT m.role FROM group_members m WHERE m.group_id = g.id AND m.user_id = $2)
                   AS my_role
            FROM groups g JOIN users o ON o.id = g.owner_id
            WHERE g.id = $1
        """
        async with self.session_factory() as conn:
            row = await conn.fetchrow(query, group_id, user_id)
        if row is None:
            raise EmptyResult
        return Group.model_validate(dict(row))

    @handle_exception
    async def list_for_user(self, user_id: UUID) -> list[Group]:
        """Groups the user is in, by name."""
        query = f"""
            SELECT {_GROUP_COLUMNS}, m.role AS my_role
            FROM group_members m
            JOIN groups g ON g.id = m.group_id
            JOIN users o ON o.id = g.owner_id
            WHERE m.user_id = $1
            ORDER BY lower(g.name), g.id
        """
        async with self.session_factory() as conn:
            rows = await conn.fetch(query, user_id)
        return [Group.model_validate(dict(row)) for row in rows]

    @handle_exception
    async def list_all(self, user_id: UUID) -> list[Group]:
        """Все группы сервиса (режим администратора): роль, если состоит; иначе — как редактор."""
        query = f"""
            SELECT {_GROUP_COLUMNS},
                   coalesce(m.role, 'editor') AS my_role, (m.role IS NOT NULL) AS is_member
            FROM groups g
            JOIN users o ON o.id = g.owner_id
            LEFT JOIN group_members m ON m.group_id = g.id AND m.user_id = $1
            ORDER BY (m.role IS NULL), lower(g.name), g.id
        """
        async with self.session_factory() as conn:
            rows = await conn.fetch(query, user_id)
        return [Group.model_validate(dict(row)) for row in rows]

    @handle_exception
    async def role_of(self, group_id: UUID, user_id: UUID) -> GroupRole | None:
        """Role of the user in the group; ``None`` — not a member."""
        async with self.session_factory() as conn:
            role = await conn.fetchval(
                "SELECT role FROM group_members WHERE group_id = $1 AND user_id = $2",
                group_id,
                user_id,
            )
        return GroupRole(role) if role else None

    @handle_exception
    async def roles_of(self, user_id: UUID) -> dict[UUID, GroupRole]:
        """All groups of the user with the role in each."""
        async with self.session_factory() as conn:
            rows = await conn.fetch(
                "SELECT group_id, role FROM group_members WHERE user_id = $1", user_id
            )
        return {row["group_id"]: GroupRole(row["role"]) for row in rows}

    @handle_exception
    async def update_group(
        self,
        group_id: UUID,
        name: str | None,
        description: str | None,
        notify_publish: bool | None,
    ) -> None:
        """Change the name, the description, notifications about publications."""
        query = """
            UPDATE groups
            SET name = coalesce($2, name), description = coalesce($3, description),
                notify_publish = coalesce($4, notify_publish), updated_at = now()
            WHERE id = $1
        """
        async with self.session_factory() as conn:
            result = await conn.execute(query, group_id, name, description, notify_publish)
        if result == "UPDATE 0":
            raise EmptyResult

    @handle_exception
    async def delete_to_archive(self, group_id: UUID, deleted_by: UUID) -> list[UUID]:
        """Delete the group: schemas of its automations go to the archive; history, members,
        invites and credentials of the group are deleted.

        Returns:
            Ids of the deleted automations.

        Raises:
            EmptyResult: No such group.
            GroupHasActiveError: An automation of the group is switched on.
        """
        async with self.session_factory() as conn, conn.transaction():
            name = await conn.fetchval("SELECT name FROM groups WHERE id = $1 FOR UPDATE", group_id)
            if name is None:
                raise EmptyResult
            rows = await conn.fetch(
                "SELECT id, status FROM automations WHERE group_id = $1 FOR UPDATE", group_id
            )
            if any(row["status"] == "active" for row in rows):
                raise GroupHasActiveError
            ids = [row["id"] for row in rows]
            for automation_id in ids:
                await conn.execute(
                    "SELECT archive_automation($1, 'group', $2, $3)",
                    automation_id,
                    deleted_by,
                    name,
                )
                await conn.execute("SELECT purge_automation($1)", automation_id)
            await conn.execute("DELETE FROM credentials WHERE group_id = $1", group_id)
            await conn.execute("DELETE FROM groups WHERE id = $1", group_id)
        return ids

    # ── members ──

    @handle_exception
    async def members(self, group_id: UUID) -> list[GroupMember]:
        """Members: the owner first, then by joining."""
        query = """
            SELECT m.user_id, u.name, u.username, u.telegram_id, m.role, m.joined_at
            FROM group_members m JOIN users u ON u.id = m.user_id
            WHERE m.group_id = $1
            ORDER BY (m.role = 'owner') DESC, m.joined_at, m.user_id
        """
        async with self.session_factory() as conn:
            rows = await conn.fetch(query, group_id)
        return [GroupMember.model_validate(dict(row)) for row in rows]

    @handle_exception
    async def set_role(self, group_id: UUID, user_id: UUID, role: GroupRole) -> None:
        """Change the role of a member who is not the owner.

        Raises:
            EmptyResult: No such member (or it is the owner).
        """
        async with self.session_factory() as conn:
            result = await conn.execute(
                """UPDATE group_members SET role = $3
                   WHERE group_id = $1 AND user_id = $2 AND role <> 'owner'""",
                group_id,
                user_id,
                role,
            )
        if result == "UPDATE 0":
            raise EmptyResult

    @handle_exception
    async def remove_member(self, group_id: UUID, user_id: UUID) -> None:
        """Remove a member who is not the owner (left or excluded).

        Raises:
            EmptyResult: No such member (or it is the owner).
        """
        async with self.session_factory() as conn, conn.transaction():
            result = await conn.execute(
                """DELETE FROM group_members
                   WHERE group_id = $1 AND user_id = $2 AND role <> 'owner'""",
                group_id,
                user_id,
            )
            if result == "DELETE 0":
                raise EmptyResult
            await conn.execute(
                "UPDATE groups SET pending_owner_id = NULL WHERE id = $1 AND pending_owner_id = $2",
                group_id,
                user_id,
            )

    # ── owner ──

    @handle_exception
    async def offer_owner(self, group_id: UUID, user_id: UUID | None) -> None:
        """Offer the ownership to a member (``None`` — cancel the offer)."""
        async with self.session_factory() as conn:
            await conn.execute(
                "UPDATE groups SET pending_owner_id = $2, updated_at = now() WHERE id = $1",
                group_id,
                user_id,
            )

    @handle_exception
    async def accept_owner(self, group_id: UUID, user_id: UUID) -> UUID:
        """The offered member takes the ownership; the old owner becomes an editor.

        Credentials of the group move to the new owner with the group (stage 3).

        Returns:
            The old owner.

        Raises:
            EmptyResult: Nothing was offered to this user.
        """
        async with self.session_factory() as conn, conn.transaction():
            old = await conn.fetchval(
                """SELECT owner_id FROM groups
                   WHERE id = $1 AND pending_owner_id = $2 FOR UPDATE""",
                group_id,
                user_id,
            )
            if old is None:
                raise EmptyResult
            await conn.execute(
                "UPDATE group_members SET role = 'editor' WHERE group_id = $1 AND user_id = $2",
                group_id,
                old,
            )
            await conn.execute(
                "UPDATE group_members SET role = 'owner' WHERE group_id = $1 AND user_id = $2",
                group_id,
                user_id,
            )
            await conn.execute(
                """UPDATE groups SET owner_id = $2, pending_owner_id = NULL, updated_at = now()
                   WHERE id = $1""",
                group_id,
                user_id,
            )
            await conn.execute(
                "UPDATE credentials SET owner_id = $2, updated_at = now() WHERE group_id = $1",
                group_id,
                user_id,
            )
        return UUID(str(old))

    @handle_exception
    async def force_owner(self, group_id: UUID, user_id: UUID) -> UUID:
        """An admin makes a member the owner (the owner was blocked).

        Credentials of the old owner do not pass: credentials of the group are deleted.

        Returns:
            The old owner.

        Raises:
            EmptyResult: No such group, or the user is not in it.
        """
        async with self.session_factory() as conn, conn.transaction():
            old = await conn.fetchval(
                "SELECT owner_id FROM groups WHERE id = $1 FOR UPDATE", group_id
            )
            member = await conn.fetchval(
                "SELECT true FROM group_members WHERE group_id = $1 AND user_id = $2",
                group_id,
                user_id,
            )
            if old is None or not member:
                raise EmptyResult
            await conn.execute(
                "UPDATE group_members SET role = 'editor' WHERE group_id = $1 AND user_id = $2",
                group_id,
                old,
            )
            await conn.execute(
                "UPDATE group_members SET role = 'owner' WHERE group_id = $1 AND user_id = $2",
                group_id,
                user_id,
            )
            await conn.execute(
                """UPDATE groups SET owner_id = $2, pending_owner_id = NULL, updated_at = now()
                   WHERE id = $1""",
                group_id,
                user_id,
            )
            await conn.execute(
                """UPDATE credentials SET deleted_at = now()
                   WHERE group_id = $1 AND deleted_at IS NULL""",
                group_id,
            )
        return UUID(str(old))

    # ── invites ──

    @handle_exception
    async def create_invite(
        self,
        group_id: UUID,
        token_hash: str,
        role: GroupRole,
        max_uses: int,
        expires_at: datetime,
        created_by: UUID,
    ) -> GroupInvite:
        """Store a new invite (only the hash of its token)."""
        query = f"""
            INSERT INTO group_invites AS i (group_id, token_hash, role, max_uses, expires_at,
                                            created_by)
            VALUES ($1, $2, $3, $4, $5, $6)
            RETURNING {_INVITE_COLUMNS}
        """
        async with self.session_factory() as conn:
            row = await conn.fetchrow(
                query, group_id, token_hash, role, max_uses, expires_at, created_by
            )
        return GroupInvite.model_validate(dict(row))

    @handle_exception
    async def invites(self, group_id: UUID) -> list[GroupInvite]:
        """Working invites of the group, newest first."""
        query = f"""
            SELECT {_INVITE_COLUMNS} FROM group_invites i
            WHERE i.group_id = $1 AND {_INVITE_VALID}
            ORDER BY i.created_at DESC
        """
        async with self.session_factory() as conn:
            rows = await conn.fetch(query, group_id)
        return [GroupInvite.model_validate(dict(row)) for row in rows]

    @handle_exception
    async def revoke_invite(self, group_id: UUID, invite_id: UUID) -> None:
        """Revoke an invite.

        Raises:
            EmptyResult: No such invite in the group.
        """
        async with self.session_factory() as conn:
            result = await conn.execute(
                """UPDATE group_invites SET revoked_at = now()
                   WHERE id = $1 AND group_id = $2 AND revoked_at IS NULL""",
                invite_id,
                group_id,
            )
        if result == "UPDATE 0":
            raise EmptyResult

    @handle_exception
    async def preview_invite(self, token_hash: str) -> InvitePreview:
        """What the link invites to.

        Raises:
            EmptyResult: No such link.
        """
        query = f"""
            SELECT g.id AS group_id, g.name AS group_name, o.name AS owner_name, i.role,
                   ({_INVITE_VALID}) AS valid
            FROM group_invites i
            JOIN groups g ON g.id = i.group_id
            JOIN users o ON o.id = g.owner_id
            WHERE i.token_hash = $1
        """
        async with self.session_factory() as conn:
            row = await conn.fetchrow(query, token_hash)
        if row is None:
            raise EmptyResult
        return InvitePreview.model_validate(dict(row))

    @handle_exception
    async def accept_invite(self, token_hash: str, user_id: UUID) -> tuple[UUID, GroupRole]:
        """Join the group by the link.

        Returns:
            The group and the role the user got.

        Raises:
            EmptyResult: No such link.
            InviteInvalidError: Revoked, expired or used up.
            AlreadyMemberError: The user is in the group.
            MemberLimitError, GroupLimitError: Limits.
        """
        async with self.session_factory() as conn, conn.transaction():
            row = await conn.fetchrow(
                f"""SELECT i.id, i.group_id, i.role, ({_INVITE_VALID}) AS valid
                    FROM group_invites i WHERE i.token_hash = $1 FOR UPDATE""",
                token_hash,
            )
            if row is None:
                raise EmptyResult
            if not row["valid"]:
                raise InviteInvalidError
            group_id = row["group_id"]
            await conn.execute("SELECT 1 FROM groups WHERE id = $1 FOR UPDATE", group_id)
            exists = await conn.fetchval(
                "SELECT true FROM group_members WHERE group_id = $1 AND user_id = $2",
                group_id,
                user_id,
            )
            if exists:
                raise AlreadyMemberError
            members = await conn.fetchval(
                "SELECT count(*) FROM group_members WHERE group_id = $1", group_id
            )
            if members >= MAX_MEMBERS:
                raise MemberLimitError
            if await self._groups_of(conn, user_id) >= MAX_GROUPS:
                raise GroupLimitError
            await conn.execute(
                "INSERT INTO group_members (group_id, user_id, role) VALUES ($1, $2, $3)",
                group_id,
                user_id,
                row["role"],
            )
            await conn.execute("UPDATE group_invites SET uses = uses + 1 WHERE id = $1", row["id"])
        return group_id, GroupRole(row["role"])

    @staticmethod
    async def _groups_of(conn: asyncpg.Connection, user_id: UUID) -> int:
        count: int = await conn.fetchval(
            "SELECT count(*) FROM group_members WHERE user_id = $1", user_id
        )
        return count
