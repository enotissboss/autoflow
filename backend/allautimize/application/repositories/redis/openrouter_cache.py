"""Cache of OpenRouter answers (Redis): spending of keys, the catalog of models."""

import json
from typing import Any
from uuid import UUID

from redis.asyncio import Redis  # type: ignore[import-untyped]

__all__ = ["OpenRouterCache"]


class OpenRouterCache:
    """JSON answers of OpenRouter: ``openrouter:key:<credential>``, ``openrouter:models``.

    Never holds the API key itself: only what OpenRouter told about it.
    """

    _KEY = "openrouter:key:"
    _MODELS = "openrouter:models"

    def __init__(self, redis: Redis) -> None:
        """Init.

        Args:
            redis: Redis client.
        """
        self._redis = redis

    async def key_info(self, credential_id: UUID) -> dict[str, Any] | None:
        """Cached spending of the key of a credential."""
        return await self._get(self._KEY + str(credential_id))

    async def set_key_info(self, credential_id: UUID, value: dict[str, Any], ttl: int) -> None:
        """Remember spending of the key of a credential for ``ttl`` seconds."""
        await self._redis.set(self._KEY + str(credential_id), json.dumps(value), ex=ttl)

    async def models(self) -> list[dict[str, Any]] | None:
        """Cached catalog of models."""
        value = await self._get(self._MODELS)
        return value.get("models") if value is not None else None

    async def set_models(self, models: list[dict[str, Any]], ttl: int) -> None:
        """Remember the catalog of models for ``ttl`` seconds."""
        await self._redis.set(self._MODELS, json.dumps({"models": models}), ex=ttl)

    async def _get(self, key: str) -> dict[str, Any] | None:
        raw = await self._redis.get(key)
        if raw is None:
            return None
        value: dict[str, Any] = json.loads(raw)
        return value
