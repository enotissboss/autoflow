"""Results of the auth service (between the service and the entry points)."""

from enum import StrEnum

from allautimize.application.models.db.users import User
from allautimize.core.models.base import BaseModel

__all__ = ["LoginStart", "PollStatus", "LoginPoll", "ConfirmStatus", "LoginConfirm"]


class LoginStart(BaseModel):
    """Started login: what to give the browser.

    Attributes:
        token: One-time login token.
        nonce: Value for the ``login_nonce`` cookie.
        bot_link: Link to the login bot with the token.
        expires_in: Lifetime of the token, seconds.
    """

    token: str
    nonce: str
    bot_link: str
    expires_in: int


class PollStatus(StrEnum):
    """State of a login for the browser."""

    WAITING = "waiting"
    CONFIRMED = "confirmed"
    EXPIRED = "expired"


class LoginPoll(BaseModel):
    """Result of a poll. ``session_token`` and ``user`` are set only when confirmed."""

    status: PollStatus
    user: User | None = None
    session_token: str | None = None


class ConfirmStatus(StrEnum):
    """What the login bot tells the user after Start."""

    CONFIRMED = "confirmed"
    EXPIRED = "expired"


class LoginConfirm(BaseModel):
    """Result of Start in the login bot."""

    status: ConfirmStatus
    user: User | None = None
    is_new: bool = False
