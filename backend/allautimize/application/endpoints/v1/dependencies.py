"""Common dependencies of the endpoints: session, access, Origin check, cookies."""

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import Cookie, Depends, Request, Response

from allautimize.application.auth.service import AuthService
from allautimize.application.models.db.users import ADMIN_ROLES, User, UserRole, UserStatus
from allautimize.core.models.exceptions.base import ForbiddenError, UnAuthorized
from allautimize.core.settings import settings

__all__ = [
    "SESSION_COOKIE",
    "LOGIN_NONCE_COOKIE",
    "session_user",
    "current_user",
    "require_admin",
    "verify_origin",
    "client_ip",
    "set_cookie",
    "delete_cookie",
]

#: str: Cookie with the session token (path ``/``, 30 days).
SESSION_COOKIE = "session"
#: str: Cookie that binds a login token to the browser (path ``/api/v1/auth``, 5 min).
LOGIN_NONCE_COOKIE = "login_nonce"

_UNSAFE_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})

#: dict[str, str]: Text of 403 by the status of the user (contract: Forbidden).
_FORBIDDEN_MESSAGES = {
    UserStatus.PENDING: "Доступ ожидает подтверждения администратора.",
    UserStatus.BLOCKED: "Доступ запрещён.",
}


@inject
async def session_user(
    auth: FromDishka[AuthService],
    session: str | None = Cookie(default=None, alias=SESSION_COOKIE),
) -> User:
    """User of the session in any status (for ``/auth/me``).

    Raises:
        UnAuthorized: No session (401).
    """
    user = await auth.get_session_user(session)
    if user is None:
        raise UnAuthorized("Требуется вход.")
    return user


async def current_user(user: User = Depends(session_user)) -> User:
    """Active user: ``pending`` and ``blocked`` get 403.

    Raises:
        ForbiddenError: The user is not active.
    """
    if user.status != UserStatus.ACTIVE:
        raise ForbiddenError(_FORBIDDEN_MESSAGES[UserStatus(user.status)])
    return user


async def require_admin(user: User = Depends(current_user)) -> User:
    """Active admin.

    Raises:
        ForbiddenError: The user is not an admin.
    """
    if user.role not in ADMIN_ROLES:
        raise ForbiddenError("Доступно только администратору.")
    if not user.admin_mode:
        raise ForbiddenError("Включите режим администратора.")
    return user


async def require_superadmin(user: User = Depends(require_admin)) -> User:
    """Главный владелец сервиса во включённом режиме администратора.

    Raises:
        ForbiddenError: Не главный владелец.
    """
    if user.role != UserRole.SUPERADMIN:
        raise ForbiddenError("Доступно только главному владельцу.")
    return user


async def verify_origin(request: Request) -> None:
    """Protection against requests from other sites with our cookies (CSRF).

    A changing request with an ``Origin`` header passes only from ``AUTH__ALLOWED_ORIGINS``.
    Without ``Origin`` (not a browser) the request passes: cookies are ``SameSite=Lax``.

    Raises:
        ForbiddenError: Request from another site.
    """
    origin = request.headers.get("origin")
    if (
        request.method in _UNSAFE_METHODS
        and origin is not None
        and origin not in settings.AUTH.ALLOWED_ORIGINS
    ):
        raise ForbiddenError("Запрос с другого сайта отклонён.")


def client_ip(request: Request) -> str:
    """Address of the client for rate limits (uvicorn takes it from proxy headers)."""
    return request.client.host if request.client else "unknown"


def set_cookie(response: Response, name: str, value: str, max_age: int, path: str) -> None:
    """Set an ``HttpOnly; SameSite=Lax`` cookie (``Secure`` by ``AUTH__COOKIE_SECURE``)."""
    response.set_cookie(
        name,
        value,
        max_age=max_age,
        path=path,
        httponly=True,
        secure=settings.AUTH.COOKIE_SECURE,
        samesite="lax",
    )


def delete_cookie(response: Response, name: str, path: str) -> None:
    """Delete a cookie set by :func:`set_cookie`."""
    response.delete_cookie(
        name, path=path, httponly=True, secure=settings.AUTH.COOKIE_SECURE, samesite="lax"
    )
