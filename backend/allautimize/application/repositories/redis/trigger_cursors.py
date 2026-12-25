"""Where the trigger sources stopped (Redis): the last scheduler tick, Telegram offsets."""

from redis.asyncio import Redis  # type: ignore[import-untyped]

__all__ = ["TriggerCursors"]


class TriggerCursors:
    """Where the trigger sources stopped: the last scheduler tick, Telegram offsets."""

    _SCHEDULE_TICK = "executor:schedule:last_tick"
    _TG_OFFSET = "executor:tg:offset:"
    _OTHER = "executor:cursor:"

    def __init__(self, redis: Redis) -> None:
        """Init.

        Args:
            redis: Redis client.
        """
        self._redis = redis

    async def last_schedule_tick(self) -> float | None:
        """Unix time of the last handled scheduler tick."""
        value = await self._redis.get(self._SCHEDULE_TICK)
        return float(value) if value is not None else None

    async def set_last_schedule_tick(self, at: float) -> None:
        """Remember the handled scheduler tick."""
        await self._redis.set(self._SCHEDULE_TICK, str(at))

    async def telegram_offset(self, credential_id: str) -> int | None:
        """Next ``offset`` of ``getUpdates`` of a bot."""
        value = await self._redis.get(self._TG_OFFSET + credential_id)
        return int(value) if value is not None else None

    async def set_telegram_offset(self, credential_id: str, offset: int) -> None:
        """Remember the next ``offset`` of a bot."""
        await self._redis.set(self._TG_OFFSET + credential_id, str(offset))

    async def value(self, key: str) -> str | None:
        """A cursor of another source (a mailbox folder: ``email:<credential>:<folder>``)."""
        found = await self._redis.get(self._OTHER + key)
        if found is None:
            return None
        return found.decode() if isinstance(found, bytes) else str(found)

    async def set_value(self, key: str, value: str) -> None:
        """Remember a cursor of another source."""
        await self._redis.set(self._OTHER + key, value)
