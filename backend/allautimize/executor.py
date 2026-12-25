"""Точка входа executor.

Запуск (рабочая папка — ``backend``)::

    python -m allautimize.executor

Executor — отдельный процесс. Он принимает команды backend и задачи на выполнение
из RabbitMQ, слушает триггеры (воркеры) и выполняет схемы автоматизаций.

Порядок жизненного цикла FastStream:
    on_startup → подключение брокера и запуск подписчиков → after_startup
    → … работа … →
    on_shutdown → остановка подписчиков и брокера → after_shutdown (закрытие DI-контейнера)
"""

import asyncio
import socket
from uuid import uuid4

from dishka_faststream import setup_dishka
from faststream import FastStream

from allautimize.application.executor.consumers import control, run
from allautimize.application.executor.metrics import ExecutorMetrics
from allautimize.application.executor.workers.base import BaseWorker
from allautimize.application.executor.workers.reconciler import Reconciler
from allautimize.application.repositories.rabbitmq.topology import RabbitTopology
from allautimize.core.container import create_executor_container
from allautimize.core.logger import get_logger
from allautimize.core.settings import settings
from allautimize.infrastructure.connectors.rabbitmq import create_broker

__all__ = ["create_executor"]

logger = get_logger(__name__)


def create_executor() -> FastStream:
    """Собрать приложение executor: брокер, подписчики, DI-контейнер, хуки старта и остановки."""
    # Сколько задач executor обрабатывает одновременно (prefetch RabbitMQ).
    broker = create_broker(prefetch_count=settings.EXECUTOR.CONCURRENCY)
    # Id of this instance: its own control queue, so every instance gets every event.
    instance_id = f"{socket.gethostname()}-{uuid4().hex[:8]}"

    # 1. Подписчики подключаются к брокеру до старта приложения.
    broker.include_router(control.create_router(instance_id))  # включение / выключение
    broker.include_router(run.router)  # задачи на выполнение схем

    # 2. DI: этот же брокер попадает в контейнер и отдаётся публикаторам.
    container = create_executor_container(broker)

    app = FastStream(broker, logger=logger)
    # finalize_container=True — контейнер (пулы БД, Redis) закрывается в after_shutdown.
    setup_dishka(container, app, auto_inject=True, finalize_container=True)

    @app.after_startup
    async def start() -> None:
        """Брокер подключён, подписчики запущены: поднять триггеры и воркеры."""
        await (await container.get(RabbitTopology)).ensure()  # exchange и очереди
        # Метрики Prometheus — только внутри сети docker, наружу порт не публикуется.
        (await container.get(ExecutorMetrics)).serve(settings.EXECUTOR.METRICS_PORT)
        # Индекс триггеров — до воркеров: планировщик и Telegram сразу видят автоматизации.
        await (await container.get(Reconciler)).reconcile()
        for worker in await container.get(list[BaseWorker]):  # сверка, планировщик, Telegram
            await worker.start()
        logger.info("Executor started.", extra={"context": {"instance_id": instance_id}})

    @app.on_shutdown
    async def stop() -> None:
        """Перед остановкой брокера: перестать принимать новые события."""
        for worker in reversed(await container.get(list[BaseWorker])):
            await worker.stop()
        logger.info("Executor is stopping.")

    return app


if __name__ == "__main__":
    asyncio.run(create_executor().run())
