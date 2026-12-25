"""Server configuration."""

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from prometheus_fastapi_instrumentator import Instrumentator
from pydantic import ValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from allautimize.application.endpoints.routes import __routes__
from allautimize.application.services.assistant import ASSISTANT_MAX_BODY
from allautimize.core.container import setup_dishka_containers
from allautimize.core.models.base import BaseAPIException
from allautimize.core.models.exceptions.repository import DriverError
from allautimize.core.models.types.fastapi import FastAPITypes
from allautimize.core.settings import settings
from allautimize.infrastructure.middlewares.body_size import BodySizeLimitMiddleware
from allautimize.infrastructure.middlewares.handle_http_exceptions import (
    handle_api_exceptions,
    handle_drivers_exceptions,
    handle_http_exception,
    handle_internal_exception,
    handle_request_validation_exception,
    handle_validation_exception,
)
from allautimize.infrastructure.middlewares.request_id import RequestIDMiddleware
from allautimize.lifespan import lifespan

__all__ = ["Server"]


class Server:
    """Register all requirements for the correct work of server instance.

    Attributes:
        __app:
            ``FastAPI`` application instance.
    """

    __app: FastAPI

    def __init__(self, app: FastAPI):
        """Initialize server instance. Register all requirements for the
        correct work of server instance.

        Args:
            app:
                ``FastAPI`` application instance.
        """

        self.__app = app
        self._register_routes(app)
        self._register_http_exceptions(app)
        dishka_container = setup_dishka_containers(app)
        self.__app.state.dishka_container = dishka_container  # noqa

    def get_app(self) -> FastAPI:
        """Getter of the current application instance.

        Returns:
            ``FastAPI`` application instance.
        """
        return self.__app

    @staticmethod
    def _register_routes(app: FastAPITypes.instance) -> None:
        """Include routers in ``FastAPI`` instance from ``__routes__``.

        Args:
            app:
                ``FastAPI`` application instance.

        Returns:
            None
        """
        __routes__.register_routes(app)

    @staticmethod
    def _register_http_exceptions(app: FastAPITypes.instance) -> None:
        """Register http exceptions.

        instance handle ``BaseApiExceptions`` raises inside functions.

        Args:
            app:
                ``FastAPI`` application instance.

        Returns:
            None
        """

        app.add_exception_handler(BaseAPIException, handle_api_exceptions)  # type: ignore[arg-type]
        app.add_exception_handler(
            StarletteHTTPException, handle_http_exception  # type: ignore[arg-type]
        )
        app.add_exception_handler(
            RequestValidationError, handle_request_validation_exception  # type: ignore[arg-type]
        )
        app.add_exception_handler(DriverError, handle_drivers_exceptions)  # type: ignore[arg-type]
        app.add_exception_handler(
            ValidationError, handle_validation_exception  # type: ignore[arg-type]
        )
        app.add_exception_handler(Exception, handle_internal_exception)


def create_app() -> FastAPI:
    """Create ``FastAPI`` application.

    :func:`.create_app` is a global point of your application.
    In :func:`.create_app` you can add all your middlewares, routes, dependencies, etc.
    required for global server startup.

    Examples:
        For start building your application, you should provide to uvicorn this point of
        your application::

            $ uvicorn app:create_app --reload

        When you need to connect TOKEN-based auth strategy, you can add dependency to
        ``FastAPI`` instance::
    """
    fastapi_kwargs = {
        "title": "AutoFlow",
        "version": "0.1.0",
        "docs_url": "/api/docs" if settings.API.DEBUG_MODE else None,
        "redoc_url": "/api/redoc" if settings.API.DEBUG_MODE else None,
        # Всегда доступен: по нему фронтенд генерирует типы (npm run gen:api).
        "openapi_url": "/api/openapi.json",
    }

    app = FastAPI(**fastapi_kwargs, lifespan=lifespan)

    if settings.API.DEBUG_MODE:
        app.add_middleware(
            CORSMiddleware,  # noqa
            allow_origins=["*"],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    # Слишком большое тело — 413 до чтения (внутри RequestIDMiddleware: у ответа есть request_id).
    app.add_middleware(
        BodySizeLimitMiddleware,
        max_bytes=settings.API.MAX_BODY_SIZE,
        # «Помощь ИИ»: до 5 файлов по 10 МБ (nginx пропускает столько же).
        overrides={r"/api/v1/automations/[0-9a-fA-F-]+/assistant": ASSISTANT_MAX_BODY},
    )
    # request_id для всех запросов, в том числе для ошибок вне роутов (404, 405, 422).
    app.add_middleware(RequestIDMiddleware)

    instrumentator = Instrumentator()
    instrumentator.instrument(app).expose(app, endpoint="/metrics", include_in_schema=False)
    return Server(app).get_app()
