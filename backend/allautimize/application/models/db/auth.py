"""Records of the site login stored in Redis."""

from enum import StrEnum
from uuid import UUID

from allautimize.core.models.base import BaseModel

__all__ = ["LoginTokenStatus", "LoginToken"]


class LoginTokenStatus(StrEnum):
    """State of a login token: the user has not pressed Start yet, or has."""

    WAITING = "waiting"
    CONFIRMED = "confirmed"


class LoginToken(BaseModel):
    """One-time login token.

    Attributes:
        nonce: Value of the ``login_nonce`` cookie of the browser that started the login:
            the token can be finished only in the same browser.
        status: ``confirmed`` after Start in the login bot.
        user_id: User who confirmed the login.
    """

    nonce: str
    status: LoginTokenStatus = LoginTokenStatus.WAITING
    user_id: UUID | None = None
