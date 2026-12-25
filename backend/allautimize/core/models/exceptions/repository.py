"""Exceptions for repository layer."""

from fastapi import status

from allautimize.core.models.base import BaseAPIException

__all__ = [
    "UniqueViolation",
    "EmptyResult",
    "DriverError",
    "ForeignKeyViolation",
]


class UniqueViolation(BaseAPIException):
    message = "Not unique."
    status_code = status.HTTP_409_CONFLICT
    code = "conflict"


class EmptyResult(BaseAPIException):
    message = "Не найдено."
    status_code = status.HTTP_404_NOT_FOUND
    code = "not_found"


class ForeignKeyViolation(BaseAPIException):
    message = "Foreign key violation."
    status_code = status.HTTP_409_CONFLICT
    code = "conflict"


class DriverError(BaseAPIException):
    """Exception for internal driver errors."""

    message = "Internal driver error."
    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    details: str

    def __init__(self, details: str = None):  # type: ignore
        """In case of message is None, a default message will be used.

        Args:
            details: Details of exception raised from driver.
        """

        if details:
            self.details = details

        super().__init__()
