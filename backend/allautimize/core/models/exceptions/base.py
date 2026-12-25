"""Module with base exceptions for the application."""

from typing import Any

from starlette import status

from allautimize.core.models.base import BaseAPIException

__all__ = [
    "NotFoundError",
    "UnAuthorized",
    "ForbiddenError",
    "ConflictError",
    "TooManyRequestsError",
    "ValidationFailedError",
]


class NotFoundError(BaseAPIException):
    message = "Не найдено."
    status_code = status.HTTP_404_NOT_FOUND
    code = "not_found"


class UnAuthorized(BaseAPIException):
    message = "Вы не авторизованы."
    status_code = status.HTTP_401_UNAUTHORIZED
    code = "unauthorized"


class ForbiddenError(BaseAPIException):
    message = "Доступ запрещен."
    status_code = status.HTTP_403_FORBIDDEN
    code = "forbidden"


class ConflictError(BaseAPIException):
    message = "Конфликт."
    status_code = status.HTTP_409_CONFLICT
    code = "conflict"


class TooManyRequestsError(BaseAPIException):
    message = "Слишком много запросов. Попробуйте позже."
    status_code = status.HTTP_429_TOO_MANY_REQUESTS
    code = "rate_limited"

    def __init__(self, retry_after: int, message: str | None = None):
        """Init error with the ``Retry-After`` header.

        Args:
            retry_after: In how many seconds the client may retry.
            message: Text for the user (default — :attr:`message`).
        """
        super().__init__(message)
        self.headers = {"Retry-After": str(retry_after)}


class ValidationFailedError(BaseAPIException):
    """422 with field errors found by the code (not by FastAPI), e.g. errors of a schema graph."""

    message = "Ошибка валидации."
    status_code = status.HTTP_422_UNPROCESSABLE_ENTITY
    code = "validation_error"

    def __init__(self, details: list[dict[str, Any]], message: str | None = None):
        """Init error.

        Args:
            details: Errors in the contract ``FieldError`` format: ``{loc, msg, type}``.
            message: Text for the user (default — :attr:`message`).
        """
        super().__init__(message)
        self.details = details
