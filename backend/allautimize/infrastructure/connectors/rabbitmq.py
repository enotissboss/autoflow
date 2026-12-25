"""RabbitMQ: создание брокера и провайдеры dishka для разных процессов.

Код создания брокера общий для всех процессов, а объект брокера у каждого процесса свой
(у каждого процесса своё соединение с RabbitMQ). Отличается только жизненный цикл:

- API и бот входа брокер только публикуют — его закрывает DI-провайдер
  :class:`RabbitMQConnectorProvider`, а подключается он при первой публикации
  (``RabbitTopology.ensure``): без RabbitMQ вход и список автоматизаций работают;
- executor ещё и подписывается на очереди — брокер создаётся в ``executor.py``,
  подключается и закрывается FastStream, а в DI он попадает готовым через
  :class:`ExecutorRabbitMQProvider`.
"""

from collections.abc import AsyncIterable

from dishka import Provider, Scope, from_context, provide
from faststream.rabbit import Channel, RabbitBroker

from allautimize.core.logger import get_logger
from allautimize.core.settings import settings

__all__ = [
    "create_broker",
    "RabbitMQConnectorProvider",
    "ExecutorRabbitMQProvider",
]


def create_broker(prefetch_count: int | None = None) -> RabbitBroker:
    """Создать брокер RabbitMQ. Единая точка создания для всех процессов.

    Args:
        prefetch_count: Сколько сообщений подписчик получает одновременно.
            Нужен только процессу с подписчиками (executor). Процессам, которые
            только публикуют, не задаётся.

    Returns:
        Неподключённый брокер.
    """
    return RabbitBroker(
        url=settings.RABBITMQ.DSN,
        default_channel=Channel(prefetch_count=prefetch_count),
        logger=get_logger("faststream.rabbit"),
    )


class RabbitMQConnectorProvider(Provider):
    """Брокер для процессов, которые только публикуют (API, бот входа).

    Брокер отдаётся неподключённым: подключение и объявление exchange и очередей —
    перед первой публикацией (``RabbitTopology.ensure``). Закрывается вместе с контейнером.
    """

    @provide(scope=Scope.APP)
    async def get_rabbitmq_broker(self) -> AsyncIterable[RabbitBroker]:
        """Создать брокер и по завершении закрыть его."""
        broker = create_broker()
        try:
            yield broker
        finally:
            await broker.stop()


class ExecutorRabbitMQProvider(Provider):
    """Брокер executor.

    Создаётся в ``executor.py`` до сборки контейнера (подписчики подключаются к нему
    до старта), подключается и закрывается FastStream. Контейнер только отдаёт этот же
    объект зависимостям — например, публикаторам задач на выполнение.
    """

    broker = from_context(provides=RabbitBroker, scope=Scope.APP)
