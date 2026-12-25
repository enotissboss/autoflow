"""ASGI middleware that rejects too large request bodies before they are read."""

import re

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

__all__ = ["BodySizeLimitMiddleware"]


class BodySizeLimitMiddleware:
    """413 in the ``Error`` format when ``Content-Length`` is above the limit.

    Requests without ``Content-Length`` come through nginx, which sets it after buffering
    the body (and has its own ``client_max_body_size``).
    """

    def __init__(
        self, app: ASGIApp, max_bytes: int, overrides: dict[str, int] | None = None
    ) -> None:
        """Init middleware.

        Args:
            app: Next ASGI application.
            max_bytes: Largest allowed body, bytes.
            overrides: Other limits by path (regular expression of the whole path), e.g. files
                of «Помощь ИИ».
        """
        self._app = app
        self._max_bytes = max_bytes
        self._overrides = [(re.compile(path), size) for path, size in (overrides or {}).items()]

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Handle one ASGI call.

        Args:
            scope: ASGI scope.
            receive: ASGI receive.
            send: ASGI send.
        """
        if scope["type"] == "http":
            length = dict(scope["headers"]).get(b"content-length")
            if length is not None and length.isdigit() and int(length) > self._limit(scope["path"]):
                request_id = scope.get("state", {}).get("request_id")
                response = JSONResponse(
                    {
                        "code": "payload_too_large",
                        "message": "Слишком большой запрос.",
                        "request_id": str(request_id),
                    },
                    status_code=413,
                )
                await response(scope, receive, send)
                return
        await self._app(scope, receive, send)

    def _limit(self, path: str) -> int:
        """Largest body for the path."""
        for pattern, size in self._overrides:
            if pattern.fullmatch(path):
                return size
        return self._max_bytes
