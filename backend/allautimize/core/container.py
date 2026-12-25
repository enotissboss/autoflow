"""Сборка DI-контейнеров dishka для процессов проекта.

У проекта четыре процесса: API, executor, бот входа и browser (Chromium «Действий на сайте»).
Каждый собирает свой контейнер из общих провайдеров и провайдеров, нужных только ему.
Код подключений и репозиториев общий, а объекты (пулы соединений, брокер) у каждого процесса свои.
"""

from dishka import AsyncContainer, Provider, make_async_container
from dishka.integrations.fastapi import setup_dishka
from fastapi import FastAPI
from faststream.rabbit import RabbitBroker

from allautimize.application.auth.container import AuthProvider
from allautimize.application.clients.container import ClientsProvider
from allautimize.application.executor.container import ExecutorProvider
from allautimize.application.repositories.postgresql.container import PostgreSQLRepositoryProvider
from allautimize.application.repositories.rabbitmq.container import RabbitMQRepositoryProvider
from allautimize.application.repositories.redis.container import RedisRepositoryProvider
from allautimize.application.repositories.system.container import SystemRepositoryProvider
from allautimize.application.services.container import ServiceProvider
from allautimize.infrastructure.connectors.postgresql import PostgreSQLConnectorProvider
from allautimize.infrastructure.connectors.rabbitmq import (
    ExecutorRabbitMQProvider,
    RabbitMQConnectorProvider,
)
from allautimize.infrastructure.connectors.redis import RedisConnectorProvider
from allautimize.infrastructure.crypto import CryptoProvider

__all__ = [
    "create_api_container",
    "create_executor_container",
    "create_authbot_container",
    "create_browser_container",
    "setup_dishka_containers",
]


def _common_providers() -> list[Provider]:
    """Провайдеры, общие для всех процессов: подключения, репозитории, клиенты, сервисы."""
    return [
        PostgreSQLConnectorProvider(),
        RedisConnectorProvider(),
        CryptoProvider(),
        PostgreSQLRepositoryProvider(),
        RedisRepositoryProvider(),
        RabbitMQRepositoryProvider(),
        SystemRepositoryProvider(),
        ClientsProvider(),
        ServiceProvider(),
    ]


def create_api_container() -> AsyncContainer:
    """Контейнер API: общие провайдеры + брокер только для публикации."""
    return make_async_container(
        *_common_providers(),
        RabbitMQConnectorProvider(),
        AuthProvider(),
    )


def create_executor_container(broker: RabbitBroker) -> AsyncContainer:
    """Контейнер executor.

    Args:
        broker: Брокер, созданный в ``executor.py``. Им управляет FastStream,
            контейнер только отдаёт его зависимостям.
    """
    return make_async_container(
        *_common_providers(),
        ExecutorRabbitMQProvider(),
        ExecutorProvider(),
        context={RabbitBroker: broker},
    )


def create_authbot_container() -> AsyncContainer:
    """Контейнер бота входа: общие провайдеры + брокер для публикации.

    Брокер нужен, чтобы при блокировке пользователя выключать его автоматизации.
    """
    return make_async_container(
        *_common_providers(),
        RabbitMQConnectorProvider(),
        AuthProvider(),
    )


def create_browser_container() -> AsyncContainer:
    """Контейнер browser: только прокси, Chromium и исполнитель сценариев.

    Postgres, Redis и подключения пользователей ему не нужны: сценарий приходит целиком,
    ответ уходит executor, а тот уже сохраняет скриншоты и результат.
    """
    # Импорт здесь: playwright есть только в образе browser (группа зависимостей browser),
    # API, executor и бот входа собирают свои контейнеры без него.
    from allautimize.application.browser.container import BrowserProvider

    return make_async_container(BrowserProvider())


def setup_dishka_containers(app: FastAPI) -> AsyncContainer:
    """Собрать контейнер API и подключить его к FastAPI.

    Args:
        app: Приложение FastAPI.

    Returns:
        Контейнер API. Закрывать при остановке приложения (в lifespan).
    """
    container = create_api_container()
    setup_dishka(container, app)
    return container
