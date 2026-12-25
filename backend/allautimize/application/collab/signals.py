"""Signals to the collab hubs of all API instances (Redis pub/sub) and the hub of this process."""

import json
from typing import Any
from uuid import UUID

from redis.asyncio import Redis  # type: ignore[import-untyped]

from allautimize.application.collab.hub import CONTROL_CHANNEL, CollabHub
from allautimize.core.logger import get_logger

__all__ = ["CollabSignals", "set_hub", "get_hub"]

logger = get_logger(__name__)

_hub: CollabHub | None = None


def set_hub(hub: CollabHub | None) -> None:
    """The hub of this API process (lifespan)."""
    global _hub
    _hub = hub


def get_hub() -> CollabHub | None:
    """The hub of this API process; ``None`` outside the API (executor, tests)."""
    return _hub


class CollabSignals:
    """«Re-check the roles now»: after excluding a member, changing a role, deleting."""

    def __init__(self, redis: Redis) -> None:
        """Init signals.

        Args:
            redis: Redis.
        """
        self._redis = redis

    async def members_changed(self, group_id: UUID, user_id: UUID | None = None) -> None:
        """Roles of a member (``None`` — of everybody) of the group changed."""
        await self._send({"group_id": str(group_id), "user_id": str(user_id) if user_id else None})

    async def automation_deleted(self, automation_id: UUID) -> None:
        """The automation is deleted: everybody in its editor is disconnected."""
        await self._send({"automation_id": str(automation_id), "deleted": True})

    async def _send(self, data: dict[str, Any]) -> None:
        try:
            await self._redis.publish(CONTROL_CHANNEL, json.dumps(data))
        except Exception:  # boundary: the role is re-checked by the hub anyway every few seconds
            logger.warning("Collab signal is not sent.", exc_info=True)
