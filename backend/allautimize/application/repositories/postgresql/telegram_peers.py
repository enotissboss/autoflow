"""Repository of the ``telegram_peers`` table: people a bot or an account of a credential saw."""

from dataclasses import dataclass
from uuid import UUID

from allautimize.application.repositories.postgresql.base_repository import BaseRepository
from allautimize.application.repositories.postgresql.handlers.handle_exception import (
    handle_exception,
)

__all__ = ["TelegramPeerRepository", "Peer"]


@dataclass(frozen=True)
class Peer:
    """A person a bot or an account saw.

    Attributes:
        user_id: Telegram id.
        username: ``@username`` without ``@``, may be empty.
        first_name: Name.
        private: Wrote in private: a bot may write to them.
    """

    user_id: int
    username: str = ""
    first_name: str = ""
    private: bool = False


class TelegramPeerRepository(BaseRepository):
    """Peers of credentials: filled by the Telegram listener, read by the send blocks."""

    @handle_exception
    async def remember(self, credential_id: UUID, peers: list[Peer]) -> None:
        """Save or refresh people seen (``private`` once true stays true)."""
        if not peers:
            return
        query = """
            INSERT INTO telegram_peers (credential_id, user_id, username, first_name, private)
            VALUES ($1, $2, $3, $4, $5)
            ON CONFLICT (credential_id, user_id) DO UPDATE
            SET username = EXCLUDED.username, first_name = EXCLUDED.first_name,
                private = telegram_peers.private OR EXCLUDED.private, last_seen = now()
        """
        async with self.session_factory() as conn:
            await conn.executemany(
                query,
                [(credential_id, p.user_id, p.username, p.first_name, p.private) for p in peers],
            )

    @handle_exception
    async def by_username(self, credential_id: UUID, username: str) -> Peer | None:
        """The person with this ``@username`` the credential saw, or ``None``."""
        query = """
            SELECT user_id, username, first_name, private FROM telegram_peers
            WHERE credential_id = $1 AND lower(username) = lower($2) AND username <> ''
            ORDER BY last_seen DESC LIMIT 1
        """
        async with self.session_factory() as conn:
            row = await conn.fetchrow(query, credential_id, username.lstrip("@"))
        return Peer(**dict(row)) if row is not None else None
