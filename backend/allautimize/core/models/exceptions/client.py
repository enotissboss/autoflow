"""Client exceptions."""

from starlette import status

from allautimize.core.models.base import BaseAPIException
from allautimize.core.models.types.strings import NotEmptyStr

__all__ = [
    "BaseClientException",
    "BaseExceptionFromClient",
    "BadRequestFromClient",
]


class BaseClientException(BaseAPIException):
    def __init__(self, client_name: str):
        super().__init__(
            message=NotEmptyStr(self.message.format(client_name)),  # type: ignore
        )


class BaseExceptionFromClient(BaseAPIException):
    message = "Ошибка при коммуникации с внешним сервисом."
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE


class BadRequestFromClient(BaseAPIException):
    message = "Внешний сервис вернул ошибку."
    status_code = status.HTTP_400_BAD_REQUEST
