"""Handlers of the login bot (process ``authbot``).

- ``/start login_<token>`` — ask to confirm the login with the button «Это я, войти»;
- the button ``login:<token>`` — confirm the login to the site;
- ``/start`` without a token — explain how to log in;
- buttons ✅/❌ under a new request — decision of an admin.
"""

from uuid import UUID

from aiogram import F, Router
from aiogram.filters import CommandObject, CommandStart
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message
from dishka.integrations.aiogram import FromDishka, inject

from allautimize.application.auth.service import (
    APPROVE_CALLBACK,
    BLOCK_CALLBACK,
    LOGIN_CALLBACK,
    LOGIN_START_PREFIX,
    AuthService,
)
from allautimize.application.models.app.auth import ConfirmStatus
from allautimize.application.models.db.users import UserStatus
from allautimize.core.models.exceptions.base import ForbiddenError
from allautimize.core.models.exceptions.repository import EmptyResult

__all__ = ["router"]

router = Router(name="login_bot")

#: dict[str, str]: Reply after Start by the status of the user.
_REPLIES = {
    UserStatus.ACTIVE: "✅ Вход выполнен. Вернитесь на сайт — страница обновится сама.",
    UserStatus.PENDING: (
        "Заявка на доступ отправлена администратору. Вернитесь на сайт: доступ откроется "
        "после подтверждения, я сообщу сюда."
    ),
    UserStatus.BLOCKED: "⛔ Доступ к AutoFlow запрещён.",
}
_EXPIRED_REPLY = "Ссылка для входа устарела. Нажмите «Войти через Telegram» на сайте ещё раз."
_HOW_TO_LOGIN = "Чтобы войти в AutoFlow, нажмите «Войти через Telegram» на сайте."
_CONFIRM_QUESTION = (
    "Войти на сайт AutoFlow под вашим аккаунтом Telegram?\n\n"
    "Нажимайте, только если вы сами только что нажали «Войти через Telegram» на сайте. "
    "Если ссылку прислал кто-то другой — ничего не нажимайте."
)
_CONFIRM_BUTTON = "Это я, войти"


@router.message(CommandStart(deep_link=True))
@inject
async def start_with_payload(
    message: Message,
    command: CommandObject,
    auth: FromDishka[AuthService],
) -> None:
    """``/start login_<token>`` from the site link: ask to confirm with a button.

    Start alone does not log in: a link sent by someone else would otherwise log the
    stranger's browser in under this account.
    """
    payload = command.args or ""
    if message.from_user is None or not payload.startswith(LOGIN_START_PREFIX):
        await message.answer(_HOW_TO_LOGIN)
        return
    token = payload.removeprefix(LOGIN_START_PREFIX)
    if not await auth.is_login_waiting(token):
        await message.answer(_EXPIRED_REPLY)
        return
    button = InlineKeyboardButton(text=_CONFIRM_BUTTON, callback_data=f"{LOGIN_CALLBACK}{token}")
    await message.answer(
        _CONFIRM_QUESTION, reply_markup=InlineKeyboardMarkup(inline_keyboard=[[button]])
    )


@router.callback_query(F.data.startswith(LOGIN_CALLBACK))
@inject
async def confirm_login_button(callback: CallbackQuery, auth: FromDishka[AuthService]) -> None:
    """Button «Это я, войти»: confirm the login of the user who pressed it."""
    user = callback.from_user
    result = await auth.confirm_login(
        token=(callback.data or "").removeprefix(LOGIN_CALLBACK),
        telegram_id=user.id,
        username=user.username,
        name=user.full_name,
    )
    if result.status == ConfirmStatus.EXPIRED or result.user is None:
        reply = _EXPIRED_REPLY
    else:
        reply = _REPLIES[UserStatus(result.user.status)]
    # Кнопка одноразовая: убираем её, чтобы не нажать второй раз.
    if isinstance(callback.message, Message):
        await callback.message.edit_text(reply)
    await callback.answer()


@router.message(CommandStart())
async def start_without_payload(message: Message) -> None:
    """``/start`` without a token: the user opened the bot by hand."""
    await message.answer(_HOW_TO_LOGIN)


@router.callback_query(F.data.startswith(APPROVE_CALLBACK) | F.data.startswith(BLOCK_CALLBACK))
@inject
async def admin_decision(callback: CallbackQuery, auth: FromDishka[AuthService]) -> None:
    """Button ✅/❌ under a request: approve or block the user."""
    data = callback.data or ""
    approve = data.startswith(APPROVE_CALLBACK)
    try:
        user_id = UUID(data.split(":", 1)[1])
        row = await auth.decide_from_bot(callback.from_user.id, user_id, approve)
    except (ValueError, EmptyResult):
        await callback.answer("Пользователь не найден.", show_alert=True)
        return
    except ForbiddenError as exc:
        await callback.answer(str(exc.detail), show_alert=True)
        return

    decision = "✅ Доступ открыт" if approve else "❌ Отклонено"
    if isinstance(callback.message, Message) and callback.message.text:
        await callback.message.edit_text(f"{callback.message.text}\n\n{decision}: {row.name}.")
    await callback.answer(decision)
