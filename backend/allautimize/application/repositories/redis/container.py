"""Redis repositories module."""

from dishka import Provider, Scope, provide
from redis.asyncio import Redis  # type: ignore[import-untyped]

from allautimize.application.repositories.redis.ai_quota import AiQuota
from allautimize.application.repositories.redis.auth import LoginTokenRepository, SessionRepository
from allautimize.application.repositories.redis.base_repository import BaseRedisRepository
from allautimize.application.repositories.redis.dedup import Dedup
from allautimize.application.repositories.redis.locks import RedisLock
from allautimize.application.repositories.redis.openrouter_cache import OpenRouterCache
from allautimize.application.repositories.redis.rate_limiter import RateLimiter
from allautimize.application.repositories.redis.screenshots import ScreenshotStore
from allautimize.application.repositories.redis.telegram_logins import TelegramLogins
from allautimize.application.repositories.redis.trigger_cursors import TriggerCursors


class RedisRepositoryProvider(Provider):
    """Redis repository provider."""

    @provide(scope=Scope.REQUEST)
    async def get_base_redis_repository(self, redis_session: Redis) -> BaseRedisRepository:
        return BaseRedisRepository(redis_session)

    @provide(scope=Scope.REQUEST)
    async def get_login_token_repository(self, redis_session: Redis) -> LoginTokenRepository:
        """Provide login tokens repository."""
        return LoginTokenRepository(redis_session)

    @provide(scope=Scope.REQUEST)
    async def get_session_repository(self, redis_session: Redis) -> SessionRepository:
        """Provide sessions repository."""
        return SessionRepository(redis_session)

    @provide(scope=Scope.REQUEST)
    async def get_rate_limiter(self, redis_session: Redis) -> RateLimiter:
        """Provide rate limiter."""
        return RateLimiter(redis_session)

    @provide(scope=Scope.REQUEST)
    async def get_redis_lock(self, redis_session: Redis) -> RedisLock:
        """Provide locks shared by the executor instances."""
        return RedisLock(redis_session)

    @provide(scope=Scope.REQUEST)
    async def get_dedup(self, redis_session: Redis) -> Dedup:
        """Provide deduplication of trigger events."""
        return Dedup(redis_session)

    @provide(scope=Scope.REQUEST)
    async def get_trigger_cursors(self, redis_session: Redis) -> TriggerCursors:
        """Provide cursors of the trigger sources."""
        return TriggerCursors(redis_session)

    @provide(scope=Scope.REQUEST)
    async def get_ai_quota(self, redis_session: Redis) -> AiQuota:
        """Provide the daily limit of AI requests."""
        return AiQuota(redis_session)

    @provide(scope=Scope.REQUEST)
    async def get_openrouter_cache(self, redis_session: Redis) -> OpenRouterCache:
        """Provide the cache of OpenRouter answers."""
        return OpenRouterCache(redis_session)

    @provide(scope=Scope.REQUEST)
    async def get_telegram_logins(self, redis_session: Redis) -> TelegramLogins:
        """Provide the states of logins of Telegram accounts."""
        return TelegramLogins(redis_session)

    @provide(scope=Scope.REQUEST)
    async def get_screenshot_store(self, redis_session: Redis) -> ScreenshotStore:
        """Provide the screenshots of runs («Действия на сайте»)."""
        return ScreenshotStore(redis_session)
