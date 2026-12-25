"""Ручки входа: через бота входа, сессия в httpOnly cookie."""

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Cookie, Depends, Request, Response, status

from allautimize.application.auth.service import AuthService
from allautimize.application.endpoints.v1.dependencies import (
    LOGIN_NONCE_COOKIE,
    SESSION_COOKIE,
    client_ip,
    current_user,
    delete_cookie,
    session_user,
    set_cookie,
    verify_origin,
)
from allautimize.application.models.api.auth import (
    AdminModeRequest,
    SessionStatus,
    TelegramLoginPoll,
    TelegramLoginPollRequest,
    TelegramLoginStart,
    User,
)
from allautimize.application.models.api.common import Error
from allautimize.application.models.app.auth import PollStatus
from allautimize.application.models.db import users as db
from allautimize.application.services.avatars import AvatarService
from allautimize.core.models.base.request_id_route import RequestIDRoute
from allautimize.core.models.exceptions.base import NotFoundError
from allautimize.core.settings import settings

__all__ = ["router"]

#: str: Path of the ``login_nonce`` cookie: it is sent only to the auth endpoints.
_NONCE_PATH = "/api/v1/auth"

router = APIRouter(
    prefix="/api/v1/auth",
    tags=["Auth"],
    route_class=RequestIDRoute,
    dependencies=[Depends(verify_origin)],
)

_RATE_LIMITED = {status.HTTP_429_TOO_MANY_REQUESTS: {"model": Error}}


@router.post(
    "/telegram/start",
    response_model=TelegramLoginStart,
    operation_id="startTelegramLogin",
    summary="Начать вход через Telegram-бота",
    responses=_RATE_LIMITED,
)
@inject
async def start_telegram_login(
    request: Request,
    response: Response,
    auth: FromDishka[AuthService],
) -> TelegramLoginStart:
    """Одноразовый токен входа и ссылка на бота.

    Cookie ``login_nonce`` привязывает токен к этому браузеру.
    """
    started = await auth.start_login(client_ip(request))
    set_cookie(response, LOGIN_NONCE_COOKIE, started.nonce, started.expires_in, _NONCE_PATH)
    return TelegramLoginStart(
        token=started.token, bot_link=started.bot_link, expires_in=started.expires_in
    )


@router.post(
    "/telegram/poll",
    response_model=TelegramLoginPoll,
    operation_id="pollTelegramLogin",
    summary="Проверить, подтвердил ли пользователь вход в боте",
    responses={**_RATE_LIMITED, status.HTTP_422_UNPROCESSABLE_ENTITY: {"model": Error}},
)
@inject
async def poll_telegram_login(
    body: TelegramLoginPollRequest,
    request: Request,
    response: Response,
    auth: FromDishka[AuthService],
    login_nonce: str | None = Cookie(default=None, alias=LOGIN_NONCE_COOKIE),
) -> TelegramLoginPoll:
    """``waiting`` / ``confirmed`` (ставит cookie ``session``) / ``expired``."""
    result = await auth.poll_login(body.token, login_nonce, client_ip(request))
    if result.status != PollStatus.CONFIRMED or result.user is None or not result.session_token:
        return TelegramLoginPoll(status=result.status, user=None)
    set_cookie(response, SESSION_COOKIE, result.session_token, settings.AUTH.SESSION_TTL, "/")
    delete_cookie(response, LOGIN_NONCE_COOKIE, _NONCE_PATH)
    return TelegramLoginPoll(status=result.status, user=User.from_row(result.user))


@router.post(
    "/logout",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="logout",
    summary="Выход (удаляет сессию и cookie)",
)
@inject
async def logout(
    auth: FromDishka[AuthService],
    session: str | None = Cookie(default=None, alias=SESSION_COOKIE),
) -> Response:
    """Завершить сессию. Без сессии тоже 204."""
    await auth.logout(session)
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    delete_cookie(response, SESSION_COOKIE, "/")
    return response


@router.get(
    "/session",
    response_model=SessionStatus,
    operation_id="getSessionStatus",
    summary="Вошёл ли человек (всегда 200)",
)
@inject
async def get_session_status(
    auth: FromDishka[AuthService],
    session: str | None = Cookie(default=None, alias=SESSION_COOKIE),
) -> SessionStatus:
    """Для обложки и Docs: гость — норма, поэтому без 401 (и без ошибки в консоли браузера)."""
    user = await auth.get_session_user(session)
    return SessionStatus(signed_in=user is not None and user.status == db.UserStatus.ACTIVE)


@router.get(
    "/me",
    response_model=User,
    operation_id="getMe",
    summary="Текущий пользователь (в любом статусе)",
    responses={status.HTTP_401_UNAUTHORIZED: {"model": Error}},
)
async def get_me(user: db.User = Depends(session_user)) -> User:
    """401 — на страницу входа; иначе экран выбирается по ``status``."""
    return User.from_row(user)


@router.post(
    "/admin-mode",
    response_model=User,
    operation_id="setAdminMode",
    summary="Включить или выключить режим администратора",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": Error},
        status.HTTP_403_FORBIDDEN: {"model": Error},
    },
)
@inject
async def set_admin_mode(
    body: AdminModeRequest,
    auth: FromDishka[AuthService],
    user: db.User = Depends(current_user),
    session: str | None = Cookie(default=None, alias=SESSION_COOKIE),
) -> User:
    """Только администраторам. Режим живёт 8 часов или до выхода; без него админ — как все."""
    return User.from_row(await auth.set_admin_mode(session or "", user, body.on))


@router.post(
    "/superadmin/accept",
    response_model=User,
    operation_id="acceptSuperadmin",
    summary="Принять главное владение сервисом",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": Error},
        status.HTTP_404_NOT_FOUND: {"model": Error},
    },
)
@inject
async def accept_superadmin(
    auth: FromDishka[AuthService], user: db.User = Depends(current_user)
) -> User:
    """Прежний главный владелец становится администратором."""
    return User.from_row(await auth.accept_superadmin(user))


@router.get(
    "/me/avatar",
    response_class=Response,
    operation_id="getMyAvatar",
    summary="Фото профиля текущего пользователя из Telegram",
    responses={
        status.HTTP_200_OK: {"content": {"image/jpeg": {}}},
        status.HTTP_401_UNAUTHORIZED: {"model": Error},
        status.HTTP_404_NOT_FOUND: {"model": Error},
    },
)
@inject
async def get_my_avatar(
    avatars: FromDishka[AvatarService],
    user: db.User = Depends(session_user),
) -> Response:
    """Картинка через сервер: токен бота и адрес файла в браузер не попадают. 404 — фото нет."""
    avatar = await avatars.get(user.telegram_id)
    if avatar is None:
        raise NotFoundError("Фото профиля нет или оно скрыто настройками приватности.")
    return Response(
        content=avatar.content,
        media_type=avatar.content_type,
        headers={"Cache-Control": f"private, max-age={AvatarService.TTL}"},
    )
