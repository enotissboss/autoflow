"""Handlers that handle internal error raise and returns ``http json``
response.

Every error is returned in the single ``Error`` format of the API contract::

    {"code": "not_found", "message": "Не найдено.", "request_id": "…", "details": [...]}

``details`` is present only for validation errors: ``[{"loc": [...], "msg": ..., "type": ...}]``.

Examples:
    For example, if in some level in code you raise error inherited by
    :class:`.BaseAPIException`::

        >>> ...  # exceptions.py
        >>> class E(BaseAPIException):
        ...     status_code = status.HTTP_409_CONFLICT
        ...     code = "conflict"
        ...     message = "test error."

        >>> ...  # some_file.py
        >>> async def some_internal_function():
        ...     raise E

    When ``some_internal_function`` called, exception will process by
    ``handle_api_exceptions`` and returns a json object with status code 409::

        {"code": "conflict", "message": "test error.", "request_id": "…"}

Headers are not logged: they contain cookies and tokens.
"""

from collections.abc import Sequence
from typing import Any

from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from starlette import status
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse

from allautimize.core.logger import get_logger
from allautimize.core.models.base import BaseAPIException
from allautimize.core.models.exceptions.base import ValidationFailedError
from allautimize.core.models.exceptions.repository import DriverError

__all__ = [
    "handle_internal_exception",
    "handle_api_exceptions",
    "handle_http_exception",
    "handle_drivers_exceptions",
    "handle_request_validation_exception",
    "handle_validation_exception",
]

logger = get_logger(__name__)

#: str: Message for errors whose details must not reach the user.
INTERNAL_ERROR_MESSAGE = "Внутренняя ошибка сервера."
#: str: Message for validation errors.
VALIDATION_ERROR_MESSAGE = "Ошибка валидации."

#: dict[int, str]: ``code`` for HTTP errors raised by FastAPI/Starlette itself.
_HTTP_STATUS_CODES: dict[int, str] = {
    status.HTTP_401_UNAUTHORIZED: "unauthorized",
    status.HTTP_403_FORBIDDEN: "forbidden",
    status.HTTP_404_NOT_FOUND: "not_found",
    status.HTTP_405_METHOD_NOT_ALLOWED: "method_not_allowed",
    status.HTTP_409_CONFLICT: "conflict",
    status.HTTP_429_TOO_MANY_REQUESTS: "rate_limited",
}


def _request_id(request: Request) -> str:
    """Get the request id assigned by ``RequestIDMiddleware``."""
    return str(getattr(request.state, "request_id", None))


def _log_context(request: Request, **extra: Any) -> dict[str, Any]:
    """Context of an error for logs, without headers and body."""
    return {
        "request_id": _request_id(request),
        "method": request.method,
        "path": request.url.path,
        **extra,
    }


def _field_errors(errors: Sequence[Any]) -> list[dict[str, Any]]:
    """Convert pydantic errors to contract ``FieldError`` (only ``loc``, ``msg``, ``type``).

    ``input`` and ``ctx`` are dropped: they may contain secrets and are not serializable.
    """
    return [
        {
            "loc": list(error.get("loc", ())),
            "msg": error.get("msg", ""),
            "type": error.get("type", ""),
        }
        for error in errors
    ]


def _error_response(
    request: Request,
    status_code: int,
    code: str,
    message: str,
    details: list[dict[str, Any]] | None = None,
) -> JSONResponse:
    """Build a response in the ``Error`` format."""
    content: dict[str, Any] = {
        "code": code,
        "message": message,
        "request_id": _request_id(request),
    }
    if details is not None:
        content["details"] = details
    return JSONResponse(status_code=status_code, content=content)


def handle_request_validation_exception(
    request: Request,
    exc: RequestValidationError,
) -> JSONResponse:
    """Handle validation errors of the request (body, query, path).

    Args:
        request:
            ``Request`` instance.
        exc:
            ``RequestValidationError`` raised by FastAPI.

    Returns:
        ``JSONResponse`` with status code 422 and ``details``.
    """
    details = _field_errors(exc.errors())
    logger.info(
        "Request validation error.",
        extra={"context": _log_context(request, type="Request Validation Error", details=details)},
    )
    return _error_response(
        request,
        status.HTTP_422_UNPROCESSABLE_ENTITY,
        "validation_error",
        VALIDATION_ERROR_MESSAGE,
        details,
    )


def handle_validation_exception(request: Request, exc: ValidationError) -> JSONResponse:
    """Handle pydantic ``ValidationError`` raised inside the code.

    Args:
        request:
            ``Request`` instance.
        exc:
            ``ValidationError`` instance.

    Returns:
        ``JSONResponse`` with status code 422 and ``details``.
    """
    details = _field_errors(exc.errors())
    logger.error(
        "Validation error occurred.",
        extra={"context": _log_context(request, type="Validation Error", details=details)},
    )
    return _error_response(
        request,
        status.HTTP_422_UNPROCESSABLE_ENTITY,
        "validation_error",
        VALIDATION_ERROR_MESSAGE,
        details,
    )


def handle_drivers_exceptions(request: Request, exc: DriverError) -> JSONResponse:
    """Handle all internal exceptions to :class:`.DriverError`.

    Driver details go only to logs.

    Args:
        request:
            ``Request`` instance.
        exc:
            Exception inherited from :class:`.DriverError`.

    Returns:
        ``JSONResponse`` object with status code 500.
    """
    logger.exception(
        "Driver error occurred.",
        extra={
            "context": _log_context(
                request,
                type="Driver Error",
                error=str(getattr(exc, "details", exc)),
                exc_type=type(exc).__name__,
            ),
        },
        exc_info=exc,
    )
    return _error_response(
        request,
        status.HTTP_500_INTERNAL_SERVER_ERROR,
        "internal_error",
        INTERNAL_ERROR_MESSAGE,
    )


def handle_api_exceptions(request: Request, exc: BaseAPIException) -> JSONResponse:
    """Handle all internal exceptions that inherited from
    :class:`.BaseAPIException`.

    Args:
        request:
            ``Request`` instance.
        exc:
            Exception inherited from :class:`.BaseAPIException`.

    Returns:
        ``JSONResponse`` object with status code from ``exc.status_code``.
    """
    logger.error(
        "API exception occurred.",
        extra={
            "context": _log_context(
                request,
                type="API Exception",
                error=exc.detail,
                status_code=exc.status_code,
                code=exc.code,
            ),
        },
    )
    details = exc.details if isinstance(exc, ValidationFailedError) else None
    response = _error_response(request, exc.status_code, exc.code, str(exc.detail), details)
    if exc.headers:  # e.g. Retry-After of 429
        response.headers.update(exc.headers)
    return response


def handle_http_exception(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Handle HTTP errors raised by FastAPI/Starlette (unknown path, wrong method…).

    Args:
        request:
            ``Request`` instance.
        exc:
            ``HTTPException`` instance.

    Returns:
        ``JSONResponse`` object with status code from ``exc.status_code``.
    """
    code = _HTTP_STATUS_CODES.get(exc.status_code, "internal_error")
    logger.info(
        "HTTP exception occurred.",
        extra={
            "context": _log_context(
                request, type="HTTP Exception", error=exc.detail, status_code=exc.status_code
            ),
        },
    )
    response = _error_response(request, exc.status_code, code, str(exc.detail))
    if exc.headers:
        response.headers.update(exc.headers)
    return response


def handle_internal_exception(request: Request, exc: Exception) -> JSONResponse:
    """Handle all internal unhandled exceptions.

    Args:
        request:
            ``Request`` instance.
        exc:
            ``Exception`` instance.

    Returns:
        ``JSONResponse`` object with status code 500.
    """
    logger.exception(
        "Internal exception occurred.",
        extra={"context": _log_context(request, type="Internal Exception", error=str(exc))},
        exc_info=exc,
    )
    return _error_response(
        request,
        status.HTTP_500_INTERNAL_SERVER_ERROR,
        "internal_error",
        INTERNAL_ERROR_MESSAGE,
    )
