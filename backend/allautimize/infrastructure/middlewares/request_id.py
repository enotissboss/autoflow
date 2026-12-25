"""ASGI middleware that gives every HTTP request an id."""

from uuid import uuid4

from starlette.datastructures import MutableHeaders
from starlette.types import ASGIApp, Message, Receive, Scope, Send

__all__ = ["RequestIDMiddleware", "REQUEST_ID_HEADER"]

#: str: Response header with the request id.
REQUEST_ID_HEADER = "X-Request-ID"


class RequestIDMiddleware:
    """Put ``request_id`` into ``request.state`` and the ``X-Request-ID`` response header.

    Works for the whole application, so the id is also in errors raised outside
    routes (unknown path, wrong method, request validation).
    """

    def __init__(self, app: ASGIApp) -> None:
        """Init middleware.

        Args:
            app: Next ASGI application.
        """
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Handle one ASGI call.

        Args:
            scope: ASGI scope.
            receive: ASGI receive.
            send: ASGI send.
        """
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        request_id = str(uuid4())
        # The same dict is ``request.state`` for routes and exception handlers.
        scope.setdefault("state", {})["request_id"] = request_id

        async def send_with_request_id(message: Message) -> None:
            if message["type"] == "http.response.start":
                MutableHeaders(scope=message)[REQUEST_ID_HEADER] = request_id
            await send(message)

        await self._app(scope, receive, send_with_request_id)
