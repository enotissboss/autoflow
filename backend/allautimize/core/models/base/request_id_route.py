"""Module for request ID route class."""

from collections.abc import Callable
from uuid import uuid4

from starlette.requests import Request
from starlette.responses import Response

from allautimize.core.models.base.logger_api_route import LoggerRoute

#: str: Response header with the request id.
REQUEST_ID_HEADER = "X-Request-ID"


class RequestIDRoute(LoggerRoute):
    """Route class that guarantees a request id.

    The id is normally assigned for the whole application by ``RequestIDMiddleware``
    (``infrastructure/middlewares/request_id.py``). The route only fills it in when the
    middleware is not connected (for example, a router mounted in another app).
    """

    def get_route_handler(self) -> Callable:
        """Override the route handler to add request ID functionality.

        Returns:
            Callable: The customized route handler with request ID logic.
        """
        original_route_handler = super().get_route_handler()

        async def custom_route_handler(request: Request) -> Response:
            """Handle incoming requests and outgoing responses with request
            IDs.

            Args:
                request (Request): The incoming HTTP request.

            Returns:
                Response: The HTTP response with the `X-Request-ID` header.
            """
            request_id = getattr(request.state, "request_id", None)
            if request_id is None:
                request_id = str(uuid4())
                request.state.request_id = request_id

            response: Response = await original_route_handler(request)
            if REQUEST_ID_HEADER not in response.headers:
                response.headers[REQUEST_ID_HEADER] = str(request_id)
            return response

        return custom_route_handler
