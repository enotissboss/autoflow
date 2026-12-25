"""Подписчики RabbitMQ executor.

Здесь только роутеры с подписчиками. Брокер и приложение FastStream создаёт
``allautimize/executor.py`` и подключает роутеры через ``broker.include_router(...)``.
"""

from faststream.rabbit import RabbitRouter

__all__ = ["router"]

router = RabbitRouter()

# TODO: этап 7 — подписчики, например:
# @router.subscriber(CONTROL_QUEUE, AUTOMATION_EXCHANGE)
# async def on_control(msg: ControlMessage, triggers: FromDishka[TriggerManager]) -> None: ...
#
# @router.subscriber(RUN_QUEUE, AUTOMATION_EXCHANGE)
# async def on_run(msg: RunMessage, engine: FromDishka[Engine]) -> None: ...
