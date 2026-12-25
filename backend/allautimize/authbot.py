"""Точка входа бота входа.

Запуск (рабочая папка — ``backend``)::

    python -m allautimize.authbot

Отдельный процесс: только вход на сайт через Telegram и решения администраторов
по заявкам (CLAUDE.md §3). Боты автоматизаций пользователей живут в executor.
"""

import asyncio
import sys

from aiogram import Dispatcher
from dishka.integrations.aiogram import setup_dishka

from allautimize.application.auth.bot_handlers import router
from allautimize.application.clients.login_bot import LoginBotNotifier
from allautimize.core.container import create_authbot_container
from allautimize.core.logger import get_logger
from allautimize.core.settings import settings

__all__ = ["run_authbot"]

logger = get_logger(__name__)


async def run_authbot() -> int:
    """Запустить polling бота входа.

    Returns:
        Код выхода: 1, если токен бота не задан.
    """
    bot = LoginBotNotifier.create_bot(settings.AUTH_BOT.TOKEN.get_secret_value())
    if bot is None:
        logger.error("AUTH_BOT__TOKEN не задан: бот входа не запущен.")
        return 1

    container = create_authbot_container()
    dispatcher = Dispatcher()
    dispatcher.include_router(router)
    setup_dishka(container=container, router=dispatcher)
    try:
        logger.info("Login bot started.")
        await dispatcher.start_polling(bot, allowed_updates=["message", "callback_query"])
    finally:
        await bot.session.close()
        await container.close()
        logger.info("Login bot stopped.")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(run_authbot()))
