"""Точка входа процесса browser: Chromium для блока «Действия на сайте».

Запуск (рабочая папка — ``backend``, нужна группа зависимостей ``browser`` и Chromium)::

    uv sync --group browser && uv run playwright install chromium
    python -m allautimize.browser

Процесс берёт сценарии из очереди ``browser.tasks`` (не больше ``BROWSER__MAX_PAGES`` сразу),
выполняет их в чистом контексте Chromium и отвечает executor, который ждёт ответа.
Все запросы страницы идут через проверяющий прокси (``application/browser/proxy.py``).
"""

import asyncio

from dishka_faststream import setup_dishka
from faststream import FastStream

from allautimize.application.browser.consumer import router
from allautimize.application.browser.pool import BrowserPool
from allautimize.application.browser.proxy import EgressProxy
from allautimize.core.container import create_browser_container
from allautimize.core.logger import get_logger
from allautimize.core.settings import settings
from allautimize.infrastructure.connectors.rabbitmq import create_broker

__all__ = ["create_browser"]

logger = get_logger(__name__)


def create_browser() -> FastStream:
    """Собрать процесс browser: брокер, подписчик, DI-контейнер, старт прокси и Chromium."""
    broker = create_broker(prefetch_count=settings.BROWSER.MAX_PAGES)
    broker.include_router(router)
    container = create_browser_container()

    app = FastStream(broker, logger=logger)
    setup_dishka(container, app, auto_inject=True, finalize_container=True)

    @app.on_startup
    async def start() -> None:
        """До подписки на очередь: прокси и Chromium готовы принимать сценарии."""
        await (await container.get(EgressProxy)).start()
        await (await container.get(BrowserPool)).start()
        logger.info("Browser started.")

    @app.on_shutdown
    async def stop() -> None:
        """Перед остановкой брокера: закрыть Chromium и прокси.

        Не в after_shutdown: там DI-контейнер уже закрыт, а Chromium остался бы незакрытым до выхода.
        """
        await (await container.get(BrowserPool)).stop()
        await (await container.get(EgressProxy)).stop()

    return app


if __name__ == "__main__":
    asyncio.run(create_browser().run())
