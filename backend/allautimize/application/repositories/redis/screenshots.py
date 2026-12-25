"""Screenshots of «Действия на сайте»: they live only while their run goes on.

A screenshot is ``shot:<execution_id>:<n>`` in Redis; the output of the block keeps only this
reference, so the history of steps and the templates stay light. The engine deletes the
screenshots of a run when it finishes; the TTL covers a run that never finished.
"""

from uuid import UUID

from redis.asyncio import Redis  # type: ignore[import-untyped]

from allautimize.application.models.app.browser import SHOT_PREFIX

__all__ = ["ScreenshotStore", "shot_run"]


def shot_run(ref: str) -> UUID | None:
    """Run of a reference ``shot:<execution_id>:<n>``; ``None`` — not a reference."""
    if not ref.startswith(SHOT_PREFIX):
        return None
    run, _, number = ref.removeprefix(SHOT_PREFIX).partition(":")
    if not number.isdigit():
        return None
    try:
        return UUID(run)
    except ValueError:
        return None


class ScreenshotStore:
    """Screenshots of runs in Redis."""

    def __init__(self, redis: Redis) -> None:
        """Init.

        Args:
            redis: Redis client.
        """
        self._redis = redis

    async def put(self, execution_id: UUID, data: bytes, ttl: int) -> str:
        """Keep a screenshot of a run.

        Args:
            execution_id: Run of the screenshot.
            data: JPEG.
            ttl: Life if the run never finishes, seconds.

        Returns:
            Reference ``shot:<execution_id>:<n>``.
        """
        counter = f"{SHOT_PREFIX}{execution_id}:n"
        number = int(await self._redis.incr(counter))
        await self._redis.expire(counter, ttl)
        ref = f"{SHOT_PREFIX}{execution_id}:{number}"
        await self._redis.set(ref, data, ex=ttl)
        return ref

    async def get(self, ref: str) -> bytes | None:
        """A screenshot by its reference; ``None`` — deleted or never kept."""
        data = await self._redis.get(ref)
        return bytes(data) if data is not None else None

    async def drop(self, execution_id: UUID) -> None:
        """Delete all screenshots of a run (and its counter)."""
        keys = [key async for key in self._redis.scan_iter(match=f"{SHOT_PREFIX}{execution_id}:*")]
        if keys:
            await self._redis.delete(*keys)
