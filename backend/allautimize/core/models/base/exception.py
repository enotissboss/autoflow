"""Base exception for API."""

from fastapi import HTTPException
from starlette import status

from allautimize.core.models.types.strings import NotEmptyStr

__all__ = ["BaseAPIException", "BaseClientException", "BaseExternalClientException"]


class BaseAPIException(HTTPException):
    """Base internal API Exception.

    Attributes:
        message:
            Message of exception.
        status_code:
            Status code of exception.
        code:
            Machine-readable code for the ``Error`` response
            (``not_found``, ``conflict``, ``forbidden``…), see the API contract.

    Examples:
        Before using this class, you must create your own exception class.
        And inherit from this class.::

            >>> from allautimize import BaseAPIException
            >>> from starlette import status
            >>> class MyException(BaseAPIException):
            ...     message = "My exception"
            ...     status_code = status.HTTP_500_INTERNAL_SERVER_ERROR

        After that, you can use it in your code in some function run under fastapi::

            >>> async def my_func():
            ...     raise MyException
    """

    # TODO: Добавить магическое слово, при определении которого, будет выбираться
    #       шаблон для формирования сообщения об ошибке.

    message: (NotEmptyStr | str) | None = "Base API Exception."
    status_code: int = status.HTTP_500_INTERNAL_SERVER_ERROR
    code: str = "internal_error"

    def __init__(self, message: (NotEmptyStr | str | Exception) | None = None):
        """Init BaseAPIException.

        Args:
            message:
                Message of exception by default is "Base API Exception".
        """
        if message is not None:
            self.message = message  # type: ignore

        if isinstance(message, Exception):
            self.message = str(message)

        super().__init__(status_code=self.status_code, detail=self.message)

    @classmethod
    def generate_openapi(cls):
        return {
            cls.status_code: {
                "description": cls.message,
                "content": {
                    "application/json": {
                        "example": {
                            "code": cls.code,
                            "message": cls.message,
                            "request_id": "3f1d8a52-0000-4000-8000-000000000000",
                        },
                    },
                },
            },
        }


class BaseClientException(BaseAPIException):
    def __init__(self, client_name: str, status_code: int = 0, message: str = ""):
        if status_code == 0:
            status_code = ""  # type: ignore
        super().__init__(
            message=NotEmptyStr(
                f"{client_name} is not available now. "
                f"Status_code: {status_code}. "
                f"Message: {message}.",
            ),
        )


class BaseExternalClientException(BaseClientException):
    message = "{} is not available now"
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
