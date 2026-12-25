"""Common API models: the single error format."""

from allautimize.core.models.base import BaseModel

__all__ = ["Error", "FieldError"]


class FieldError(BaseModel):
    """Error of one field (contract schema ``FieldError``).

    Attributes:
        loc: Path to the field. The first element is the source (body/query/path).
        msg: Error text.
        type: Error type.
    """

    loc: list[str | int]
    msg: str
    type: str


class Error(BaseModel):
    """Single error format of the API (contract schema ``Error``).

    Attributes:
        code: Machine-readable code (not_found, conflict, validation_error…).
        message: Text for the user.
        request_id: Request id to find the request in logs.
        details: Field errors, only for validation errors.
    """

    code: str
    message: str
    request_id: str
    details: list[FieldError] | None = None
