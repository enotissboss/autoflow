"""Login to the site through the login bot, sessions, approval of users.

Flow:
    1. The browser calls ``start_login``: a one-time token (5 min) bound to the browser
       ``login_nonce`` cookie, and the link ``t.me/<login bot>?start=login_<token>``.
    2. The user presses Start in the bot and then the button «Это я, войти»: the bot calls
       ``confirm_login``. A new user is created ``pending`` and admins get buttons ✅/❌.
    3. The browser polls ``poll_login``: when confirmed, the token is used up and a session
       (30 days) is created.
"""

import secrets
from uuid import UUID

from allautimize.application.clients.login_bot import LoginBotNotifier, NotificationButton
from allautimize.application.models.app.auth import (
    ConfirmStatus,
    LoginConfirm,
    LoginPoll,
    LoginStart,
    PollStatus,
)
from allautimize.application.models.db.auth import LoginTokenStatus
from allautimize.application.models.db.users import (
    ADMIN_ROLES,
    AdminUserRow,
    CreateUserCommand,
    User,
    UserRole,
    UserStatus,
    is_admin,
)
from allautimize.application.models.messages.control import ControlEvent, ControlMessage
from allautimize.application.repositories.postgresql.automations import AutomationRepository
from allautimize.application.repositories.postgresql.users import UserRepository
from allautimize.application.repositories.rabbitmq.publishers import ControlPublisher
from allautimize.application.repositories.redis.auth import LoginTokenRepository, SessionRepository
from allautimize.application.repositories.redis.rate_limiter import RateLimiter
from allautimize.core.logger import get_logger
from allautimize.core.models.exceptions.base import (
    ConflictError,
    ForbiddenError,
    TooManyRequestsError,
)
from allautimize.core.models.exceptions.repository import EmptyResult
from allautimize.core.settings import settings

__all__ = [
    "AuthService",
    "LOGIN_START_PREFIX",
    "LOGIN_CALLBACK",
    "APPROVE_CALLBACK",
    "BLOCK_CALLBACK",
]

logger = get_logger(__name__)

#: str: Prefix of the Start payload of the login bot: ``/start login_<token>``.
LOGIN_START_PREFIX = "login_"
#: str: ``callback_data`` of the button «Это я, войти»: ``login:<token>`` (≤ 64 bytes).
LOGIN_CALLBACK = "login:"
#: str: ``callback_data`` prefixes of the admin buttons: ``approve:<user_id>``.
APPROVE_CALLBACK = "approve:"
BLOCK_CALLBACK = "block:"

#: tuple[int, int]: Rate limits per IP: (actions, window in seconds).
START_LIMIT = (10, 60)
POLL_LIMIT = (60, 60)


class SelfBlockError(ConflictError):
    """An admin tried to block themself."""

    message = "Нельзя заблокировать самого себя."


class AuthService:
    """Login, sessions and admin decisions about users."""

    def __init__(
        self,
        users: UserRepository,
        automations: AutomationRepository,
        login_tokens: LoginTokenRepository,
        sessions: SessionRepository,
        rate_limiter: RateLimiter,
        notifier: LoginBotNotifier,
        control: ControlPublisher,
    ) -> None:
        """Init service.

        Args:
            users: Users repository.
            automations: Automations repository (switched off when a user is blocked).
            login_tokens: One-time login tokens.
            sessions: Sessions of the site.
            rate_limiter: Limits of login attempts.
            notifier: Messages through the login bot.
            control: Events about automations for the executor (blocked user).
        """
        self._users = users
        self._automations = automations
        self._login_tokens = login_tokens
        self._sessions = sessions
        self._rate_limiter = rate_limiter
        self._notifier = notifier
        self._control = control

    # ── login ──

    async def start_login(self, client_ip: str) -> LoginStart:
        """Create a login token and the link to the login bot.

        Args:
            client_ip: Address of the browser, for the rate limit.

        Raises:
            TooManyRequestsError: Too many logins from this address.
        """
        await self._limit(f"auth:start:{client_ip}", START_LIMIT)
        token = secrets.token_urlsafe(24)
        nonce = secrets.token_urlsafe(24)
        ttl = settings.AUTH.LOGIN_TOKEN_TTL
        await self._login_tokens.create(token, nonce, ttl)
        bot_link = f"https://t.me/{settings.AUTH_BOT.USERNAME}?start={LOGIN_START_PREFIX}{token}"
        return LoginStart(token=token, nonce=nonce, bot_link=bot_link, expires_in=ttl)

    async def is_login_waiting(self, token: str) -> bool:
        """The login token exists and is not confirmed yet.

        Args:
            token: Token from the Start payload.
        """
        record = await self._login_tokens.get(token)
        return record is not None and record.status == LoginTokenStatus.WAITING

    async def confirm_login(
        self,
        token: str,
        telegram_id: int,
        username: str | None,
        name: str,
    ) -> LoginConfirm:
        """Start in the login bot: find or create the user and confirm the token.

        Args:
            token: Token from the Start payload.
            telegram_id: Telegram user who pressed Start.
            username: Their username without ``@``.
            name: Their first and last name.

        Returns:
            ``expired`` if the token is unknown, otherwise the user (any status).
        """
        record = await self._login_tokens.get(token)
        if record is None or record.status != LoginTokenStatus.WAITING:
            return LoginConfirm(status=ConfirmStatus.EXPIRED)

        is_admin = telegram_id in settings.AUTH.ADMIN_TELEGRAM_IDS
        user = await self._users.find_by_telegram_id(telegram_id)
        is_new = user is None
        if user is None:
            user = await self._users.create(
                CreateUserCommand(
                    telegram_id=telegram_id,
                    username=username,
                    name=name,
                    role=UserRole.ADMIN if is_admin else UserRole.USER,
                    status=UserStatus.ACTIVE if is_admin else UserStatus.PENDING,
                ),
            )
        elif is_admin and (user.role not in ADMIN_ROLES or user.status != UserStatus.ACTIVE):
            user = await self._users.make_admin(user.id)

        if not await self._login_tokens.confirm(token, user.id):
            return LoginConfirm(status=ConfirmStatus.EXPIRED)
        user = await self._users.record_login(user.id, username, name)
        logger.info(
            "Login confirmed in the bot.",
            extra={"context": {"user_id": str(user.id), "status": user.status, "is_new": is_new}},
        )
        if is_new and user.status == UserStatus.PENDING:
            await self._notify_admins_about(user)
        return LoginConfirm(status=ConfirmStatus.CONFIRMED, user=user, is_new=is_new)

    async def poll_login(self, token: str, nonce: str | None, client_ip: str) -> LoginPoll:
        """Check the login from the browser; when confirmed, create a session.

        Args:
            token: Login token.
            nonce: ``login_nonce`` cookie of the browser; another browser gets ``expired``.
            client_ip: Address of the browser, for the rate limit.

        Raises:
            TooManyRequestsError: Too many polls from this address.
        """
        await self._limit(f"auth:poll:{client_ip}", POLL_LIMIT)
        record = await self._login_tokens.get(token)
        if record is None or nonce is None or not secrets.compare_digest(record.nonce, nonce):
            return LoginPoll(status=PollStatus.EXPIRED)
        if record.status == LoginTokenStatus.WAITING or record.user_id is None:
            return LoginPoll(status=PollStatus.WAITING)
        # One-time: of two parallel polls only the one that deleted the token logs in.
        if not await self._login_tokens.delete(token):
            return LoginPoll(status=PollStatus.EXPIRED)

        user = await self._users.get(record.user_id)
        session_token = secrets.token_urlsafe(32)
        await self._sessions.create(session_token, user.id, settings.AUTH.SESSION_TTL)
        return LoginPoll(status=PollStatus.CONFIRMED, user=user, session_token=session_token)

    # ── sessions ──

    async def get_session_user(self, session_token: str | None) -> User | None:
        """User of the session, in any status.

        Returns:
            ``None`` if there is no such session.
        """
        if not session_token:
            return None
        user_id = await self._sessions.get_user_id(session_token)
        if user_id is None:
            return None
        user = await self._users.get(user_id)
        if is_admin(user) and await self._sessions.get_admin_mode(session_token):
            user = user.model_copy(update={"admin_mode": True})
        return user

    async def set_admin_mode(self, session_token: str, user: User, on: bool) -> User:
        """Включить или выключить режим администратора в этой сессии.

        Raises:
            ForbiddenError: Не администратор (403).
        """
        if not is_admin(user):
            raise ForbiddenError("Режим администратора — только для администраторов.")
        await self._sessions.set_admin_mode(session_token, on)
        logger.info("Admin mode switched.", extra={"context": {"user_id": str(user.id), "on": on}})
        return user.model_copy(update={"admin_mode": on})

    # ── администраторы (главный владелец) ──

    async def set_admin_role(self, superadmin: User, user_id: UUID, admin: bool) -> User:
        """Назначить или снять администратора (только главный владелец).

        Raises:
            ConflictError: Себя, или администратор из настроек сервера (409).
            EmptyResult: Нет такого активного пользователя (404).
        """
        if user_id == superadmin.id:
            raise ConflictError("Свою роль так не поменять — передайте главное владение.")
        target = await self._users.get(user_id)
        if not admin and target.telegram_id in settings.AUTH.ADMIN_TELEGRAM_IDS:
            raise ConflictError(
                "Этот администратор задан в настройках сервера — снять его можно только там."
            )
        user = await self._users.set_role(user_id, UserRole.ADMIN if admin else UserRole.USER)
        text = (
            "🛡 Вам выданы права администратора AutoFlow. "
            "Включите «Режим администратора» в меню пространства."
            if admin
            else "Права администратора AutoFlow сняты."
        )
        await self._notifier.send(user.telegram_id, text)
        return user

    async def offer_superadmin(self, superadmin: User, username: str) -> User:
        """Предложить главное владение администратору по @username; он подтверждает сам.

        Raises:
            ConflictError: Не администратор, или это вы (409).
            EmptyResult: Нет активного пользователя с таким @username (404).
        """
        target = await self._users.find_by_username(username)
        if target is None:
            raise EmptyResult
        if target.id == superadmin.id or target.role != UserRole.ADMIN:
            raise ConflictError("Главное владение передаётся только другому администратору.")
        await self._users.offer_superadmin(target.id)
        await self._notifier.send(
            target.telegram_id,
            f"👑 {superadmin.name} предлагает вам стать главным владельцем AutoFlow. "
            "Откройте сайт — там кнопка «Принять».",
        )
        return target

    async def accept_superadmin(self, user: User) -> User:
        """Принять главное владение.

        Raises:
            EmptyResult: Предложения нет (404).
        """
        old = await self._users.accept_superadmin(user.id)
        old_user = await self._users.get(old)
        await self._notifier.send(
            old_user.telegram_id, f"👑 {user.name} принял(а) главное владение AutoFlow."
        )
        return await self._users.get(user.id)

    async def logout(self, session_token: str | None) -> None:
        """End the session. Without a session nothing happens."""
        if session_token:
            await self._sessions.delete(session_token)

    # ── admin ──

    async def list_users(
        self,
        status: UserStatus | None,
        search: str | None,
        limit: int,
        offset: int,
    ) -> tuple[list[AdminUserRow], int]:
        """Users for the admin page."""
        return await self._users.list_page(status, limit, offset, search)

    async def approve(self, user_id: UUID, admin: User) -> AdminUserRow:
        """Open access: pending or blocked → active, and tell the user.

        Raises:
            EmptyResult: No such user.
        """
        user = await self._users.set_status(user_id, UserStatus.ACTIVE, admin.id)
        logger.info(
            "User approved.",
            extra={"context": {"user_id": str(user_id), "admin_id": str(admin.id)}},
        )
        await self._notifier.send(
            user.telegram_id, "✅ Доступ к AutoFlow открыт. Вернитесь на сайт."
        )
        return await self._users.get_admin_row(user_id)

    async def block(
        self, user_id: UUID, admin: User, request_id: str | None = None
    ) -> AdminUserRow:
        """Reject or block: → blocked, end sessions, switch off automations, tell the user.

        Args:
            user_id: User to block.
            admin: Admin who decides.
            request_id: Id of the API request, for the messages to the executor.

        Raises:
            SelfBlockError: The admin blocks themself (409).
            EmptyResult: No such user.
        """
        target = await self._users.get(user_id)
        if target.role in ADMIN_ROLES:
            raise ConflictError("Администратора не заблокировать — сначала снимите с него права.")
        if user_id == admin.id:
            raise SelfBlockError
        user = await self._users.set_status(user_id, UserStatus.BLOCKED, admin.id)
        ended = await self._sessions.delete_all_for_user(user_id)
        switched_off = await self._automations.deactivate_all_for_owner(user_id)
        for automation_id in switched_off:
            await self._notify_deactivated(automation_id, user_id, request_id)
        logger.info(
            "User blocked.",
            extra={
                "context": {
                    "user_id": str(user_id),
                    "admin_id": str(admin.id),
                    "sessions_ended": ended,
                    "automations_switched_off": len(switched_off),
                },
            },
        )
        await self._notifier.send(user.telegram_id, "⛔ Доступ к AutoFlow закрыт.")
        return await self._users.get_admin_row(user_id)

    async def decide_from_bot(
        self, admin_telegram_id: int, user_id: UUID, approve: bool
    ) -> AdminUserRow:
        """Decision by a button in the login bot.

        Args:
            admin_telegram_id: Who pressed the button.
            user_id: User from ``callback_data``.
            approve: ✅ — approve, ❌ — block.

        Raises:
            ForbiddenError: The button was pressed by someone who is not an active admin.
        """
        admin = await self._users.find_by_telegram_id(admin_telegram_id)
        if admin is None or admin.role not in ADMIN_ROLES or admin.status != UserStatus.ACTIVE:
            raise ForbiddenError("Решения принимает только администратор.")
        if approve:
            return await self.approve(user_id, admin)
        return await self.block(user_id, admin)

    # ── helpers ──

    async def _limit(self, key: str, limit: tuple[int, int]) -> None:
        """Count an attempt and stop when the limit is reached."""
        retry_after = await self._rate_limiter.hit(key, *limit)
        if retry_after is not None:
            raise TooManyRequestsError(retry_after=retry_after)

    async def _notify_deactivated(
        self, automation_id: UUID, owner_id: UUID, request_id: str | None
    ) -> None:
        """Tell the executor an automation is switched off; the database already has it.

        A failed publish does not fail the block: the reconcile of the executor reads
        the state from the database (stage 8).
        """
        message = ControlMessage(
            event=ControlEvent.DEACTIVATED,
            automation_id=automation_id,
            owner_id=owner_id,
            request_id=request_id,
        )
        try:
            await self._control.publish(message)
        except Exception as error:  # boundary: see the docstring
            logger.warning(
                "Control message is not published.",
                extra={"context": {"automation_id": str(automation_id), "error": repr(error)}},
            )

    async def _notify_admins_about(self, user: User) -> None:
        """Tell active admins about a new user, with buttons ✅/❌."""
        username = f" (@{user.username})" if user.username else ""
        text = f"Новая заявка на доступ: {user.name}{username}, Telegram ID {user.telegram_id}."
        buttons = [
            NotificationButton("✅ Открыть доступ", f"{APPROVE_CALLBACK}{user.id}"),
            NotificationButton("❌ Отклонить", f"{BLOCK_CALLBACK}{user.id}"),
        ]
        for admin in await self._users.list_admins():
            await self._notifier.send(admin.telegram_id, text, buttons)
