"""Жизненный цикл API (FastAPI lifespan).

Только ресурсы самого API. Боты, воркеры и выполнение автоматизаций живут
в executor и боте входа — здесь их нет.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from dishka import AsyncContainer
from fastapi import FastAPI
from redis.asyncio import ConnectionPool, Redis  # type: ignore[import-untyped]

from allautimize.application.collab.signals import set_hub
from allautimize.application.endpoints.v1.collab import create_hub
from allautimize.application.services.credentials import CredentialService
from allautimize.core.logger import get_logger

__all__ = ["lifespan"]

logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Старт и остановка API.

    Контейнер dishka создаётся в ``main.py`` (``setup_dishka_containers``) и кладётся
    в ``app.state.dishka_container`` до старта приложения.
    """
    container: AsyncContainer = app.state.dishka_container

    # Прогрев подключений — проверить их при старте, а не на первом запросе (этапы 1–2):
    # await container.get(asyncpg.Pool)
    # await container.get(RabbitBroker)

    await _backfill_secret_hashes(container)
    # Совместная правка групповых автоматизаций: комнаты, присутствие, Yjs.
    redis = Redis(connection_pool=await container.get(ConnectionPool))
    hub = create_hub(container, redis)
    await hub.start()
    app.state.collab_hub = hub
    set_hub(hub)
    logger.info("API started.")
    try:
        yield
    finally:
        set_hub(None)
        await hub.stop()
        await redis.aclose()
        await container.close()  # пулы Postgres и Redis, брокер RabbitMQ
        logger.info("API stopped.")


async def _backfill_secret_hashes(container: AsyncContainer) -> None:
    """Хэши ботов, подключённых до миграции 0007 (Р2). Ошибка не мешает старту API."""
    try:
        async with container() as request:
            service = await request.get(CredentialService)
            await service.backfill_secret_hashes()
    except Exception as exc:  # граница: старт API важнее заполнения хэшей
        logger.warning(
            "Secret hashes of credentials are not filled.", extra={"context": {"error": repr(exc)}}
        )
