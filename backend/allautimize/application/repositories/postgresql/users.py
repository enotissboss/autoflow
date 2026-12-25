"""Repository of the ``users`` table."""

from uuid import UUID

import asyncpg

from allautimize.application.models.db.users import (
    AdminUserRow,
    CreateUserCommand,
    User,
    UserRole,
    UserStatus,
)
from allautimize.application.repositories.postgresql.base_repository import BaseRepository
from allautimize.application.repositories.postgresql.handlers.handle_exception import (
    handle_exception,
)
from allautimize.core.models.exceptions.repository import EmptyResult

__all__ = ["UserRepository"]

_USER_COLUMNS = """
    u.id, u.telegram_id, u.username, u.name, u.role, u.status,
    u.created_at, u.last_login_at, u.decided_at, u.decided_by, u.superadmin_offer
"""

_ADMIN_ROW_COLUMNS = f"""
    {_USER_COLUMNS},
    admin.name AS decided_by_name,
    (SELECT count(*) FROM automations a
     WHERE a.owner_id = u.id AND a.deleted_at IS NULL) AS automations_count
"""

#: str: Filter of the admin list: ``$1`` — status, ``$2`` — search in name/username.
_LIST_WHERE = """
    ($1::text IS NULL OR u.status = $1)
    AND ($2::text IS NULL OR u.name ILIKE '%' || $2 || '%' OR u.username ILIKE '%' || $2 || '%')
"""


class UserRepository(BaseRepository):
    """Users of the site."""

    @handle_exception
    async def create(self, cmd: CreateUserCommand) -> User:
        """Create a user.

        Args:
            cmd: Data of the new user.

        Returns:
            Created user.

        Raises:
            UniqueViolation: A user with this ``telegram_id`` already exists.
        """
        query = f"""
            INSERT INTO users AS u (telegram_id, username, name, role, status)
            VALUES ($1, $2, $3, $4, $5)
            RETURNING {_USER_COLUMNS}
        """
        async with self.session_factory() as conn:
            row = await conn.fetchrow(
                query, cmd.telegram_id, cmd.username, cmd.name, cmd.role, cmd.status
            )
        return User.model_validate(dict(row))

    @handle_exception
    async def get(self, user_id: UUID) -> User:
        """Get a user by id.

        Raises:
            EmptyResult: No such user.
        """
        query = f"SELECT {_USER_COLUMNS} FROM users u WHERE u.id = $1"
        async with self.session_factory() as conn:
            row = await conn.fetchrow(query, user_id)
        if row is None:
            raise EmptyResult
        return User.model_validate(dict(row))

    @handle_exception
    async def find_by_telegram_id(self, telegram_id: int) -> User | None:
        """Find a user by Telegram id.

        Returns:
            User, or ``None`` if they never logged in.
        """
        query = f"SELECT {_USER_COLUMNS} FROM users u WHERE u.telegram_id = $1"
        async with self.session_factory() as conn:
            row = await conn.fetchrow(query, telegram_id)
        return None if row is None else User.model_validate(dict(row))

    @handle_exception
    async def record_login(self, user_id: UUID, username: str | None, name: str) -> User:
        """Save the login time and the current Telegram profile.

        Raises:
            EmptyResult: No such user.
        """
        query = f"""
            UPDATE users AS u
            SET username = $2, name = $3, last_login_at = now()
            WHERE u.id = $1
            RETURNING {_USER_COLUMNS}
        """
        async with self.session_factory() as conn:
            row = await conn.fetchrow(query, user_id, username, name)
        if row is None:
            raise EmptyResult
        return User.model_validate(dict(row))

    @handle_exception
    async def find_by_username(self, username: str) -> User | None:
        """Активный пользователь по @username (без @, без учёта регистра)."""
        query = f"""
            SELECT {_USER_COLUMNS} FROM users u
            WHERE lower(u.username) = lower($1) AND u.status = 'active'
        """
        async with self.session_factory() as conn:
            row = await conn.fetchrow(query, username.lstrip("@").strip())
        return None if row is None else User.model_validate(dict(row))

    @handle_exception
    async def set_role(self, user_id: UUID, role: UserRole) -> User:
        """Назначить или снять администратора (главного владельца так не меняют).

        Raises:
            EmptyResult: Нет такого активного пользователя или это главный владелец.
        """
        query = f"""
            UPDATE users AS u SET role = $2, superadmin_offer = false
            WHERE u.id = $1 AND u.status = 'active' AND u.role <> 'superadmin'
            RETURNING {_USER_COLUMNS}
        """
        async with self.session_factory() as conn:
            row = await conn.fetchrow(query, user_id, role)
        if row is None:
            raise EmptyResult
        return User.model_validate(dict(row))

    @handle_exception
    async def offer_superadmin(self, user_id: UUID | None) -> None:
        """Предложить главное владение администратору (``None`` — отменить предложения)."""
        async with self.session_factory() as conn, conn.transaction():
            await conn.execute("UPDATE users SET superadmin_offer = false WHERE superadmin_offer")
            if user_id is not None:
                await conn.execute(
                    "UPDATE users SET superadmin_offer = true WHERE id = $1 AND role = 'admin'",
                    user_id,
                )

    @handle_exception
    async def accept_superadmin(self, user_id: UUID) -> UUID:
        """Принять главное владение: прежний главный владелец становится администратором.

        Returns:
            Прежний главный владелец.

        Raises:
            EmptyResult: Пользователю ничего не предлагали.
        """
        async with self.session_factory() as conn, conn.transaction():
            offered = await conn.fetchval(
                """SELECT true FROM users
                   WHERE id = $1 AND superadmin_offer AND role = 'admin' FOR UPDATE""",
                user_id,
            )
            if not offered:
                raise EmptyResult
            old = await conn.fetchval("SELECT id FROM users WHERE role = 'superadmin' FOR UPDATE")
            await conn.execute("UPDATE users SET role = 'admin' WHERE role = 'superadmin'")
            await conn.execute(
                "UPDATE users SET role = 'superadmin', superadmin_offer = false WHERE id = $1",
                user_id,
            )
        return UUID(str(old))

    @handle_exception
    async def make_admin(self, user_id: UUID) -> User:
        """Make the user an active admin (their Telegram id is in ``AUTH__ADMIN_TELEGRAM_IDS``).

        Raises:
            EmptyResult: No such user.
        """
        query = f"""
            UPDATE users AS u
            SET role = CASE WHEN u.role = 'superadmin' THEN u.role ELSE 'admin' END,
                status = 'active'
            WHERE u.id = $1
            RETURNING {_USER_COLUMNS}
        """
        async with self.session_factory() as conn:
            row = await conn.fetchrow(query, user_id)
        if row is None:
            raise EmptyResult
        return User.model_validate(dict(row))

    @handle_exception
    async def set_status(self, user_id: UUID, status: UserStatus, decided_by: UUID | None) -> User:
        """Approve or block a user.

        Args:
            user_id: User.
            status: New status.
            decided_by: Admin who decided (``None`` — decided by the system).

        Raises:
            EmptyResult: No such user.
        """
        query = f"""
            UPDATE users AS u
            SET status = $2, decided_by = $3, decided_at = now()
            WHERE u.id = $1
            RETURNING {_USER_COLUMNS}
        """
        async with self.session_factory() as conn:
            row = await conn.fetchrow(query, user_id, status, decided_by)
        if row is None:
            raise EmptyResult
        return User.model_validate(dict(row))

    @handle_exception
    async def list_page(
        self,
        status: UserStatus | None,
        limit: int,
        offset: int,
        search: str | None = None,
    ) -> tuple[list[AdminUserRow], int]:
        """Users for the admin page, new first.

        Args:
            status: Only users with this status (``None`` — all).
            limit: Page size.
            offset: Rows to skip.
            search: Substring of the name or username, case-insensitive (``None`` — all).

        Returns:
            Page of users and the total number of matching users.
        """
        query = f"""
            SELECT {_ADMIN_ROW_COLUMNS}, count(*) OVER () AS total
            FROM users u
            LEFT JOIN users admin ON admin.id = u.decided_by
            WHERE {_LIST_WHERE}
            ORDER BY u.created_at DESC, u.id
            LIMIT $3 OFFSET $4
        """
        async with self.session_factory() as conn:
            rows = await conn.fetch(query, status, search, limit, offset)
            total = rows[0]["total"] if rows else await self._count(conn, status, search)
        return [AdminUserRow.model_validate(dict(row)) for row in rows], total

    @handle_exception
    async def get_admin_row(self, user_id: UUID) -> AdminUserRow:
        """Get a user as on the admin page.

        Raises:
            EmptyResult: No such user.
        """
        query = f"""
            SELECT {_ADMIN_ROW_COLUMNS}
            FROM users u
            LEFT JOIN users admin ON admin.id = u.decided_by
            WHERE u.id = $1
        """
        async with self.session_factory() as conn:
            row = await conn.fetchrow(query, user_id)
        if row is None:
            raise EmptyResult
        return AdminUserRow.model_validate(dict(row))

    @handle_exception
    async def list_admins(self) -> list[User]:
        """Active admins and the main owner: notifications about new users, «Администраторы»."""
        query = f"""SELECT {_USER_COLUMNS} FROM users u
                WHERE u.role IN ('admin', 'superadmin') AND u.status = 'active'
                ORDER BY (u.role = 'superadmin') DESC, u.name"""
        async with self.session_factory() as conn:
            rows = await conn.fetch(query)
        return [User.model_validate(dict(row)) for row in rows]

    @staticmethod
    async def _count(
        conn: asyncpg.Connection, status: UserStatus | None, search: str | None
    ) -> int:
        """Total for a page past the end (window count is unavailable without rows)."""
        total: int = await conn.fetchval(
            f"SELECT count(*) FROM users u WHERE {_LIST_WHERE}", status, search
        )
        return total
