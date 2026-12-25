"""Logging of requests to the API: one line per request.

Р3 (docs/development-plan.md): only the method, the path, the status, the duration and
``request_id`` are logged — no bodies, headers or query (they may hold secrets and personal data).
"""

import time
from typing import Callable

from fastapi import HTTPException, Request, Response
from fastapi.routing import APIRoute

from allautimize.core.logger import get_logger

__all__ = ["LoggerRoute"]

# Логгер по имени модуля: логгер на каждый URL (с id в пути) копился бы в памяти без конца.
logger = get_logger(__name__)


class LoggerRoute(APIRoute):
    """Route that logs every request once, after the response (or the error)."""

    def get_route_handler(self) -> Callable:
        """Wrap the original route handler to log the request.

        Returns:
            Callable: The route handler with logging.
        """
        original_route_handler = super().get_route_handler()

        async def custom_route_handler(request: Request) -> Response:
            """Run the handler and log method, path, status, duration and request id."""
            started = time.perf_counter()
            status_code = 500
            try:
                response = await original_route_handler(request)
                status_code = response.status_code
                return response
            except HTTPException as exc:
                status_code = exc.status_code
                raise
            finally:
                logger.info(
                    "Request handled.",
                    extra={
                        "context": {
                            "method": request.method,
                            "path": request.url.path,
                            "status_code": status_code,
                            "duration_ms": round((time.perf_counter() - started) * 1000, 1),
                            "request_id": str(getattr(request.state, "request_id", None)),
                        },
                    },
                )

        return custom_route_handler
