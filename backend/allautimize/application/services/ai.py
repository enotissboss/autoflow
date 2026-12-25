"""AI of users: spending of OpenRouter keys and the catalog of models (contract v0.9).

The key is decrypted only to ask OpenRouter about it; it is never returned, cached or logged.
"""

from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from pydantic import ValidationError
from starlette import status

from allautimize.application.blocks.base import FatalError, RetryableError
from allautimize.application.clients.openrouter import OpenRouterClient
from allautimize.application.models.app.openrouter import OpenRouterModel
from allautimize.application.models.db.ai_usage import AutomationAiUsage
from allautimize.application.models.db.users import User
from allautimize.application.repositories.postgresql.ai_usage import AiUsageRepository
from allautimize.application.repositories.postgresql.credentials import CredentialRepository
from allautimize.application.repositories.redis.openrouter_cache import OpenRouterCache
from allautimize.application.services.credential_types import OPENROUTER_CREDENTIAL, OpenRouterData
from allautimize.core.logger import get_logger
from allautimize.core.models.base import BaseAPIException
from allautimize.core.models.exceptions.base import ValidationFailedError
from allautimize.core.settings import settings
from allautimize.infrastructure.crypto import SecretBox, SecretDecryptError

__all__ = ["AiService", "KeySpending", "AiModelsUnavailableError"]

logger = get_logger(__name__)

#: int: «Обновить» asks OpenRouter again only if the cached answer is older, seconds.
_REFRESH_AFTER = 10


class AiModelsUnavailableError(BaseAPIException):
    """OpenRouter did not give the catalog of models and there is none cached."""

    message = "Не удалось получить список моделей OpenRouter. Введите id модели вручную."
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    code = "service_unavailable"


class KeySpending:
    """Spending of an OpenRouter credential: what OpenRouter says and what automations spent.

    Attributes:
        key: ``GET /key`` as a dict (:class:`OpenRouterKey` fields), ``None`` — unknown.
        credits: ``{total_credits, total_usage, balance}``, ``None`` — the key may not see it.
        error: Why OpenRouter did not answer, for the user; ``None`` — it did.
        fetched_at: When OpenRouter was asked.
        month_start: Start of the month of ``automations`` (UTC).
        automations: Spending of automations this month.
    """

    def __init__(
        self,
        key: dict[str, Any] | None,
        credits: dict[str, float] | None,
        error: str | None,
        fetched_at: datetime,
        month_start: datetime,
        automations: list[AutomationAiUsage],
    ) -> None:
        """Init."""
        self.key = key
        self.credits = credits
        self.error = error
        self.fetched_at = fetched_at
        self.month_start = month_start
        self.automations = automations


class AiService:
    """Spending of OpenRouter keys of a user and the models of OpenRouter."""

    def __init__(
        self,
        credentials: CredentialRepository,
        box: SecretBox,
        client: OpenRouterClient,
        cache: OpenRouterCache,
        usage: AiUsageRepository,
    ) -> None:
        """Init.

        Args:
            credentials: Credentials of users.
            box: Decryption of secrets.
            client: OpenRouter.
            cache: Cached answers of OpenRouter.
            usage: What automations spent.
        """
        self._credentials = credentials
        self._box = box
        self._client = client
        self._cache = cache
        self._usage = usage

    async def spending(self, user: User, credential_id: UUID, refresh: bool) -> KeySpending:
        """Spending of an OpenRouter credential of the user.

        Args:
            user: Owner of the credential.
            credential_id: OpenRouter credential.
            refresh: Ask OpenRouter again instead of the cache («Обновить»).

        Raises:
            EmptyResult: No such credential of the user (404).
            ValidationFailedError: The credential is not OpenRouter (422).
        """
        now = datetime.now(UTC)
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        automations = await self._usage.by_automation(user.id, credential_id, month_start)
        info = await self._key_info(user, credential_id, refresh, now)
        return KeySpending(
            key=info.get("key"),
            credits=info.get("credits"),
            error=info.get("error"),
            fetched_at=datetime.fromisoformat(info["fetched_at"]),
            month_start=month_start,
            automations=automations,
        )

    async def models(self) -> list[OpenRouterModel]:
        """All models of OpenRouter, cached for ``OPENROUTER__MODELS_CACHE_TTL``.

        Raises:
            AiModelsUnavailableError: OpenRouter did not answer and nothing is cached (503).
        """
        cached = await self._cache.models()
        if cached is not None:
            return [OpenRouterModel.model_validate(item) for item in cached]
        try:
            models = await self._client.models()
        except RetryableError as error:
            logger.warning("OpenRouter models are unavailable.", extra={"context": {}})
            raise AiModelsUnavailableError from error
        await self._cache.set_models(
            [model.model_dump() for model in models], settings.OPENROUTER.MODELS_CACHE_TTL
        )
        return models

    # ── helpers ──

    async def _key_info(
        self, user: User, credential_id: UUID, refresh: bool, now: datetime
    ) -> dict[str, Any]:
        """What OpenRouter says about the key: from the cache or asked now.

        Answers (and a rejected key) are cached; an unavailable OpenRouter is not.
        """
        secret = await self._credentials.get_secret(credential_id, user.id)
        if secret.type != OPENROUTER_CREDENTIAL:
            raise ValidationFailedError(
                [
                    {
                        "loc": ["path", "credential_id"],
                        "msg": "Это не подключение OpenRouter",
                        "type": "credential.type",
                    }
                ],
                "Расходы есть только у подключения OpenRouter",
            )
        cached = await self._cache.key_info(credential_id)
        if cached is not None:
            age = (now - datetime.fromisoformat(cached["fetched_at"])).total_seconds()
            if not refresh or age < _REFRESH_AFTER:
                return cached
        info: dict[str, Any] = {"key": None, "credits": None, "error": None}
        info["fetched_at"] = now.isoformat()
        try:
            data = OpenRouterData.model_validate(self._box.decrypt(secret.data_encrypted))
        except (SecretDecryptError, ValidationError):
            info["error"] = "Секрет подключения не читается: создайте подключение заново"
            return info
        api_key = data.api_key.get_secret_value()
        try:
            info["key"] = (await self._client.key_info(api_key)).model_dump()
            credits = await self._client.credits(api_key)
        except FatalError as error:
            info["error"] = error.message
        except RetryableError as error:
            info["error"] = f"{error.message}. Попробуйте обновить позже."
            return info
        else:
            if credits is not None:
                info["credits"] = {
                    "total_credits": credits.total_credits,
                    "total_usage": credits.total_usage,
                    "balance": credits.balance,
                }
        await self._cache.set_key_info(credential_id, info, settings.OPENROUTER.KEY_CACHE_TTL)
        return info
