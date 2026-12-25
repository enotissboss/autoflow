"""Telegram accounts of users (userbots over MTProto, Telethon): connections, functions, login.

- :class:`TelegramAccounts` keeps one connected client per account in the process and hands
  its new messages to the listener as :class:`TelegramUpdate` in the Bot API shape, so the
  triggers and the waits of the bots work for accounts unchanged;
- :class:`TelegramUserClient` has the functions of an account with the errors of blocks;
- :class:`TelegramLogin` signs an account in by the phone, the code and the 2FA password.

A session gives full access to the account: it is never logged, it is kept only encrypted
(``TelegramUserData``). Files of an account have ids ``tgu:<chat id>:<message id>``: the
message with the file, read again when the file is sent or downloaded.
"""

import asyncio
import hashlib
import io
import itertools
import secrets
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, TypeVar

from telethon import TelegramClient, errors, events, utils
from telethon.sessions import StringSession
from telethon.tl import types
from telethon.tl.functions.account import GetPasswordRequest
from telethon.tl.functions.messages import GetDhConfigRequest, SendReactionRequest
from telethon.tl.functions.phone import DiscardCallRequest, RequestCallRequest

from allautimize.application.blocks.base import BlockError, FatalError, RetryableError
from allautimize.application.clients.bot import MAX_DOWNLOAD, PHOTO_FILENAME, TelegramUpdate
from allautimize.core.logger import get_logger

__all__ = [
    "TelegramAccounts",
    "TelegramUserClient",
    "TelegramLogin",
    "AccountLogin",
    "AccountMe",
    "PasswordNeeded",
    "message_payload",
    "file_id_of",
]

logger = get_logger(__name__)

#: int: Timeout of one request to Telegram, seconds.
REQUEST_TIMEOUT = 20
#: int: Timeout of a file download, seconds.
DOWNLOAD_TIMEOUT = 60
#: int: FloodWait up to this many seconds is waited by Telethon itself.
FLOOD_SLEEP = 5
#: str: Name of the device in «Активные сеансы» of the account.
DEVICE = "AutoFlow"
#: int: New messages kept for the listener while it is busy.
QUEUE_SIZE = 1000
#: int: Longest reading of a chat history, seconds.
HISTORY_TIMEOUT = 90
#: str: Prefix of the file ids of accounts.
FILE_PREFIX = "tgu:"

T = TypeVar("T")


@dataclass(frozen=True)
class AccountMe:
    """Who the account is.

    Attributes:
        user_id: Telegram id.
        username: ``@username`` without ``@``, if any.
        first_name: Name.
        phone: Phone without the middle digits, ``+7 *** ** 12``.
    """

    user_id: int
    username: str | None
    first_name: str
    phone: str


@dataclass(frozen=True)
class AccountLogin:
    """State of a login between its steps (kept encrypted in Redis by the service).

    Attributes:
        session: Session of the login: the code is checked with the same auth key.
        phone_code_hash: Id of the code sent.
    """

    session: str
    phone_code_hash: str


class PasswordNeeded(Exception):
    """The account has a 2FA password: the code is accepted, the password is the next step."""

    def __init__(self, session: str, hint: str) -> None:
        """Init.

        Args:
            session: Session after the code (the password is checked with it).
            hint: Hint of the password the user set, may be empty.
        """
        super().__init__("password needed")
        self.session = session
        self.hint = hint


def _client(api_id: int, api_hash: str, session: str, updates: bool) -> TelegramClient:
    """Telethon client of a session (not connected)."""
    return TelegramClient(
        StringSession(session),
        api_id,
        api_hash,
        device_model=DEVICE,
        system_version="server",
        app_version="1.0",
        flood_sleep_threshold=FLOOD_SLEEP,
        receive_updates=updates,
        catch_up=False,
        request_retries=2,
        timeout=REQUEST_TIMEOUT,
    )


def _masked(phone: str | None) -> str:
    """Phone without the middle digits."""
    digits = "".join(ch for ch in str(phone or "") if ch.isdigit())
    if len(digits) < 6:
        return ""
    return f"+{digits[:2]} *** ** {digits[-2:]}"


def _me(user: Any) -> AccountMe:
    """:class:`AccountMe` of a Telethon ``User``."""
    return AccountMe(
        user_id=int(user.id),
        username=getattr(user, "username", None),
        first_name=str(getattr(user, "first_name", "") or ""),
        phone=_masked(getattr(user, "phone", None)),
    )


async def _call(action: Awaitable[T], timeout: float = REQUEST_TIMEOUT) -> T:
    """One request with a timeout; errors of Telegram become errors of blocks."""
    try:
        async with asyncio.timeout(timeout):
            return await action
    except BlockError:
        raise
    except Exception as error:  # noqa: BLE001 - every Telethon error is mapped
        raise user_error(error) from error


#: list[tuple[tuple[type, ...], str]]: Telethon errors that cannot be repeated → texts.
_FATAL: list[tuple[tuple[type[BaseException], ...], str]] = [
    (
        (errors.UserDeactivatedBanError, errors.PhoneNumberBannedError),
        "Аккаунт заблокирован Telegram",
    ),
    (
        (
            errors.AuthKeyUnregisteredError,
            errors.SessionRevokedError,
            errors.SessionExpiredError,
            errors.UserDeactivatedError,
            errors.AuthKeyDuplicatedError,
        ),
        "Сеанс аккаунта завершён (выход в «Активных сеансах» или новый вход): "
        "подключите аккаунт заново",
    ),
    (
        (errors.PeerFloodError,),
        "Telegram ограничил аккаунт за сообщения незнакомым людям: новые диалоги "
        "остановлены на сутки",
    ),
    ((errors.UserPrivacyRestrictedError,), "Человек запретил незнакомым писать ему"),
    ((errors.YouBlockedUserError,), "Аккаунт заблокировал этого человека"),
    (
        (errors.UsernameNotOccupiedError, errors.UsernameInvalidError),
        "Нет пользователя с таким @username",
    ),
    (
        (errors.ChatWriteForbiddenError, errors.UserBannedInChannelError),
        "Аккаунт не может писать в этот чат",
    ),
    (
        (errors.ChannelPrivateError, errors.ChatIdInvalidError),
        "Нет доступа к чату: аккаунт не состоит в нём",
    ),
    ((errors.MessageIdInvalidError,), "Сообщение не найдено"),
    (
        (errors.ApiIdInvalidError,),
        "Telegram не принял api_id и api_hash: проверьте их на my.telegram.org",
    ),
]


def user_error(error: BaseException) -> BlockError:
    """Error of a block for a Telethon error, with a text for the user."""
    if isinstance(error, errors.FloodWaitError):
        return RetryableError("Telegram просит подождать", retry_after=float(error.seconds))
    for kinds, text in _FATAL:
        if isinstance(error, kinds):
            return FatalError(text)
    if isinstance(error, errors.RPCError):
        return FatalError(f"Telegram отклонил запрос: {error.message}")
    if isinstance(error, (ConnectionError, OSError, TimeoutError)):
        return RetryableError("Telegram недоступен")
    logger.warning("Unexpected Telegram account error.", extra={"context": {"error": repr(error)}})
    return FatalError("Ошибка Telegram")


def file_id_of(chat_id: int, message_id: int) -> str:
    """Id of the file of a message of an account."""
    return f"{FILE_PREFIX}{chat_id}:{message_id}"


def _parse_file_id(file_id: str) -> tuple[int, int]:
    """Chat and message of a file id of an account.

    Raises:
        FatalError: Not a file of an account (a ``file_id`` of a bot).
    """
    parts = file_id.strip().removeprefix(FILE_PREFIX).split(":")
    if not file_id.strip().startswith(FILE_PREFIX) or len(parts) != 2:
        raise FatalError("Файл получен ботом: аккаунт может отправить только свой файл")
    try:
        return int(parts[0]), int(parts[1])
    except ValueError as error:
        raise FatalError("Неверный id файла") from error


def _chat_payload(chat: Any) -> dict[str, Any]:
    """Bot API ``Chat`` of a Telethon entity."""
    chat_id = utils.get_peer_id(chat)
    if isinstance(chat, types.User):
        return {
            "id": chat_id,
            "type": "private",
            "first_name": chat.first_name or "",
            "username": chat.username or "",
        }
    if isinstance(chat, types.Channel):
        kind = "supergroup" if chat.megagroup else "channel"
        return {
            "id": chat_id,
            "type": kind,
            "title": chat.title or "",
            "username": chat.username or "",
        }
    return {"id": chat_id, "type": "group", "title": getattr(chat, "title", "") or ""}


def _sender_payload(sender: Any) -> dict[str, Any] | None:
    """Bot API ``User`` of the author; ``None`` for posts of channels."""
    if not isinstance(sender, types.User):
        return None
    return {
        "id": sender.id,
        "is_bot": bool(sender.bot),
        "first_name": sender.first_name or "",
        "last_name": sender.last_name or "",
        "username": sender.username or "",
    }


def _photo_sizes(message: Any, chat_id: int) -> list[dict[str, Any]]:
    """Bot API ``photo`` (sizes) of a message; the file id points to the message."""
    photo = getattr(message, "photo", None)
    if photo is None:
        return []
    sizes = [s for s in getattr(photo, "sizes", []) if getattr(s, "w", 0) and getattr(s, "h", 0)]
    biggest = max(sizes, key=lambda s: s.w * s.h, default=None)
    return [
        {
            "file_id": file_id_of(chat_id, message.id),
            "file_unique_id": str(photo.id),
            "width": biggest.w if biggest else 0,
            "height": biggest.h if biggest else 0,
        }
    ]


def message_payload(message: Any, chat: Any, sender: Any) -> dict[str, Any]:
    """Bot API ``Message`` (JSON) of a Telethon message: the triggers of bots read it as is.

    Args:
        message: Telethon ``Message``.
        chat: Its chat (``User``, ``Chat`` or ``Channel``).
        sender: Its author, ``None`` for posts of channels.
    """
    chat_data = _chat_payload(chat)
    payload: dict[str, Any] = {
        "message_id": message.id,
        "date": int(message.date.timestamp()),
        "chat": chat_data,
    }
    author = _sender_payload(sender)
    if author is not None:
        payload["from"] = author
    sizes = _photo_sizes(message, chat_data["id"])
    text = message.message or ""
    if sizes:
        payload["photo"] = sizes
        if text:
            payload["caption"] = text
    elif text:
        payload["text"] = text
    if message.reply_to_msg_id:
        payload["reply_to_message"] = {"message_id": message.reply_to_msg_id}
    payload.update(_extra_payload(message, chat_data["id"], sender))
    return payload


def _extra_payload(message: Any, chat_id: int, sender: Any) -> dict[str, Any]:
    """Topic or thread, album, file and the channel of a message (TZ-controls, этап 1).

    An account does not see the text of the message it answers: only its id.
    """
    extra: dict[str, Any] = {}
    reply = getattr(message, "reply_to", None)
    if reply is not None:
        # Topic of a forum, or the thread of comments under a channel post.
        top = getattr(reply, "reply_to_top_id", None)
        if top:
            extra["message_thread_id"] = top
        elif getattr(reply, "forum_topic", False) and getattr(reply, "reply_to_msg_id", None):
            extra["message_thread_id"] = reply.reply_to_msg_id
    grouped = getattr(message, "grouped_id", None)
    if grouped:
        extra["media_group_id"] = str(grouped)
    forward = getattr(message, "fwd_from", None)
    if forward is not None and getattr(forward, "saved_from_peer", None) is not None:
        # A channel post copied into its discussion group by Telegram.
        extra["is_automatic_forward"] = bool(getattr(forward, "channel_post", None))
    document = getattr(message, "document", None)
    if document is not None and getattr(message, "photo", None) is None:
        name = next(
            (a.file_name for a in getattr(document, "attributes", []) if hasattr(a, "file_name")),
            "",
        )
        extra["document"] = {
            "file_id": file_id_of(chat_id, message.id),
            "file_name": name or "",
            "mime_type": getattr(document, "mime_type", "") or "",
        }
        extra.update(_media_payload(document, file_id_of(chat_id, message.id)))
    reactions = _reactions_payload(getattr(message, "reactions", None))
    if reactions:
        extra["reactions"] = reactions
    if isinstance(sender, types.Channel):
        extra["sender_chat"] = _chat_payload(sender)
    return extra


def _media_payload(document: Any, file_id: str) -> dict[str, Any]:
    """Round video, video, animation or voice of a document as the key of the Bot API.

    Telegram tells them apart by the attributes of the document (TZ-aurora, этап 1); the
    ``document`` of the message stays as before.
    """
    attributes = getattr(document, "attributes", []) or []
    video = next((a for a in attributes if isinstance(a, types.DocumentAttributeVideo)), None)
    audio = next((a for a in attributes if isinstance(a, types.DocumentAttributeAudio)), None)
    if any(isinstance(a, types.DocumentAttributeAnimated) for a in attributes):
        kind = "animation"
    elif video is not None:
        kind = "video_note" if video.round_message else "video"
    elif audio is not None and audio.voice:
        kind = "voice"
    else:
        return {}
    source = video if video is not None else audio
    return {
        kind: {
            "file_id": file_id,
            "duration": int(getattr(source, "duration", 0) or 0),
            "mime_type": getattr(document, "mime_type", "") or "",
        }
    }


def _reactions_payload(reactions: Any) -> list[dict[str, Any]]:
    """Emoji reactions of a message; custom and paid reactions are skipped."""
    found: list[dict[str, Any]] = []
    for result in getattr(reactions, "results", None) or []:
        reaction = getattr(result, "reaction", None)
        if not isinstance(reaction, types.ReactionEmoji):
            continue
        found.append(
            {
                "emoji": reaction.emoticon,
                "count": int(getattr(result, "count", 0) or 0),
                "mine": getattr(result, "chosen_order", None) is not None,
            }
        )
    return found


#: types.PhoneCallProtocol: Protocol of a ring: a ring has no conversation, any versions do.
_CALL_PROTOCOL = types.PhoneCallProtocol(
    min_layer=65, max_layer=92, library_versions=["4.0.0"], udp_p2p=True, udp_reflector=True
)
#: int: Bytes of the Diffie-Hellman numbers of a call.
_DH_BYTES = 256


def _g_a_hash(p: bytes, g: int, salt: bytes) -> bytes:
    """``sha256(g^a mod p)`` of a fresh ``a``: Telegram needs it to ring, the key is never made.

    The random of the server is mixed into ``a`` as the protocol asks; heavy, so in a thread.
    """
    modulus = int.from_bytes(p, "big")
    own = secrets.token_bytes(_DH_BYTES)
    mixed = bytes(x ^ y for x, y in zip(own, salt.rjust(_DH_BYTES, bytes(1)), strict=True))
    g_a = pow(g, int.from_bytes(mixed, "big"), modulus)
    return hashlib.sha256(g_a.to_bytes(_DH_BYTES, "big")).digest()


async def _answered(states: "asyncio.Queue[Any]", call_id: int, seconds: float) -> bool:
    """Whether the person picked up within ``seconds``; a decline or silence — no."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + seconds
    while (left := deadline - loop.time()) > 0:
        try:
            state = await asyncio.wait_for(states.get(), left)
        except TimeoutError:
            return False
        if getattr(state, "id", None) != call_id:
            continue
        if isinstance(state, (types.PhoneCallAccepted, types.PhoneCall)):
            return True
        if isinstance(state, types.PhoneCallDiscarded):
            return False
    return False


#: timedelta: Reactions older than this are not new (the list of recent ones comes again).
REACTION_FRESH = timedelta(minutes=10)


class _Account:
    """Connected client of one account and the queue of its new messages for the listener."""

    def __init__(self, client: TelegramClient) -> None:
        self.client = client
        self.queue: asyncio.Queue[TelegramUpdate] | None = None
        self.dialogs_loaded = False
        self.lock = asyncio.Lock()


class TelegramAccounts:
    """Accounts of the process: one connected Telethon client per session (``Scope.APP``)."""

    def __init__(self) -> None:
        """Init an empty set of accounts."""
        self._accounts: dict[str, _Account] = {}
        self._ids = itertools.count(1)

    @staticmethod
    def _key(session: str) -> str:
        # The key is a hash: the session itself does not stay in one more place.
        return hashlib.sha256(session.encode()).hexdigest()

    async def get(self, api_id: int, api_hash: str, session: str) -> TelegramClient:
        """Connected client of the account; connected on first use, again after a drop.

        Raises:
            FatalError: The session is ended or the account is banned.
            RetryableError: Telegram is unavailable.
        """
        return (await self._account(api_id, api_hash, session)).client

    async def _account(self, api_id: int, api_hash: str, session: str) -> _Account:
        key = self._key(session)
        account = self._accounts.get(key)
        if account is None:
            account = new = _Account(_client(api_id, api_hash, session, updates=True))

            async def on_message(event: Any) -> None:
                await self._on_message(new, event)

            async def on_edit(event: Any) -> None:
                await self._on_edit(new, event)

            new.client.add_event_handler(on_message, events.NewMessage(incoming=True))
            new.client.add_event_handler(on_edit, events.MessageEdited(incoming=True))

            async def on_reactions(update: Any) -> None:
                await self._on_reactions(new, update)

            new.client.add_event_handler(on_reactions, events.Raw(types.UpdateMessageReactions))
            self._accounts[key] = new
        async with account.lock:
            if not account.client.is_connected():
                await _call(account.client.connect())
                if not await _call(account.client.is_user_authorized()):
                    await account.client.disconnect()
                    self._accounts.pop(key, None)
                    raise FatalError(
                        "Сеанс аккаунта завершён (выход в «Активных сеансах» или новый вход): "
                        "подключите аккаунт заново"
                    )
        return account

    async def load_dialogs(self, client: TelegramClient) -> bool:
        """Read the chats of the account once: ids of chats become known to the client.

        A new client knows only the chats it saw; a chat by a numeric id is found after this.

        Returns:
            Whether the chats were read now (``False`` — read before).
        """
        for account in self._accounts.values():
            if account.client is client:
                if account.dialogs_loaded:
                    return False
                await _call(client.get_dialogs(), timeout=DOWNLOAD_TIMEOUT)
                account.dialogs_loaded = True
                return True
        return False

    async def updates(
        self, api_id: int, api_hash: str, session: str, timeout: float
    ) -> list[TelegramUpdate]:
        """New messages of the account since the last call, waiting up to ``timeout`` seconds.

        The first call starts listening: messages sent before it do not count (as with bots).

        Raises:
            FatalError: The session is ended or the account is banned.
            RetryableError: Telegram is unavailable.
        """
        account = await self._account(api_id, api_hash, session)
        if account.queue is None:
            account.queue = asyncio.Queue(QUEUE_SIZE)
        found: list[TelegramUpdate] = []
        try:
            found.append(await asyncio.wait_for(account.queue.get(), timeout))
        except TimeoutError:
            return []
        while not account.queue.empty():
            found.append(account.queue.get_nowait())
        return found

    def stop_listening(self, session: str) -> None:
        """Stop keeping new messages of an account (its automations are switched off)."""
        account = self._accounts.get(self._key(session))
        if account is not None:
            account.queue = None

    async def _on_message(self, account: _Account, event: Any) -> None:
        """New message of the account → the queue of the listener (if it listens)."""
        if account.queue is None:
            return
        try:
            chat = await event.get_chat()
            sender = await event.get_sender()
            payload = message_payload(event.message, chat, sender)
        except Exception:  # boundary: one strange message must not stop the others
            logger.exception("Telegram account message is not read.")
            return
        update = TelegramUpdate(
            update_id=next(self._ids),
            message=payload,
            key=f"u{payload['chat']['id']}_{payload['message_id']}",
        )
        try:
            account.queue.put_nowait(update)
        except asyncio.QueueFull:
            logger.warning("Telegram account queue is full, a message is dropped.")

    async def _on_edit(self, account: _Account, event: Any) -> None:
        """Edited message of the account → the queue of the listener (TZ-aurora, этап 4).

        Telegram sends «edited» for a new reaction too; only a message with a date of an edit
        counts, and the key holds that date: the same edit does not start a run twice.
        """
        edit_date = getattr(event.message, "edit_date", None)
        if account.queue is None or edit_date is None:
            return
        try:
            chat = await event.get_chat()
            sender = await event.get_sender()
            payload = message_payload(event.message, chat, sender)
        except Exception:  # boundary: one strange message must not stop the others
            logger.exception("Telegram account edit is not read.")
            return
        stamp = int(edit_date.timestamp())
        payload["edit_date"] = stamp
        update = TelegramUpdate(
            update_id=next(self._ids),
            message=None,
            edited=payload,
            key=f"e{payload['chat']['id']}_{payload['message_id']}_{stamp}",
        )
        try:
            account.queue.put_nowait(update)
        except asyncio.QueueFull:
            logger.warning("Telegram account queue is full, an edit is dropped.")

    async def _on_reactions(self, account: _Account, update: Any) -> None:
        """New reactions of a message → the queue, as Bot API ``message_reaction`` (этап 5).

        Telegram gives an account the recent reactions of the message (who, what, when), and
        gives them again with every change. A reaction counts once: fresh (at most
        :data:`REACTION_FRESH` old), not of the account itself, the key holds its time.
        """
        if account.queue is None:
            return
        reactions = getattr(update, "reactions", None)
        recent = getattr(reactions, "recent_reactions", None) or []
        oldest = datetime.now(UTC) - REACTION_FRESH
        try:
            chat_id = utils.get_peer_id(update.peer)
        except (TypeError, ValueError):
            return
        for reaction in recent:
            emoji = getattr(getattr(reaction, "reaction", None), "emoticon", "")
            if reaction.my or not emoji or reaction.date < oldest:
                continue
            payload = {
                "chat": {"id": chat_id},
                "message_id": update.msg_id,
                "user": await self._reactor(account.client, reaction.peer_id),
                "date": int(reaction.date.timestamp()),
                "old_reaction": [],
                "new_reaction": [{"type": "emoji", "emoji": emoji}],
            }
            key = f"r{chat_id}_{update.msg_id}_{payload['user']['id']}_{emoji}_{payload['date']}"
            try:
                account.queue.put_nowait(
                    TelegramUpdate(
                        update_id=next(self._ids), message=None, reaction=payload, key=key
                    )
                )
            except asyncio.QueueFull:
                logger.warning("Telegram account queue is full, a reaction is dropped.")

    @staticmethod
    async def _reactor(client: TelegramClient, peer: Any) -> dict[str, Any]:
        """Who put a reaction (Bot API ``User``); only the id if the account does not know them."""
        try:
            user_id = utils.get_peer_id(peer)
        except (TypeError, ValueError):
            return {"id": 0}
        try:
            entity = await _call(client.get_entity(peer))
        except (FatalError, RetryableError):
            return {"id": user_id}
        return _sender_payload(entity) or {"id": user_id}

    async def close(self) -> None:
        """Disconnect all accounts."""
        for account in self._accounts.values():
            try:
                await account.client.disconnect()
            except Exception:  # noqa: BLE001 - closing anyway
                logger.info("Telegram account disconnect failed.")
        self._accounts.clear()


class TelegramUserClient:
    """Functions of the accounts of users. No state: the client comes with every call."""

    def __init__(self, accounts: TelegramAccounts) -> None:
        """Init.

        Args:
            accounts: Connected accounts (chats are read once when a chat is not known).
        """
        self._accounts = accounts

    async def _entity(self, client: TelegramClient, chat_id: int | str) -> Any:
        """Input entity of a chat; unknown numeric id — the chats are read once and tried again.

        Raises:
            FatalError: The account has no such chat.
            RetryableError: Telegram is unavailable.
        """
        if isinstance(chat_id, str) and not chat_id.startswith("@") and chat_id != "me":
            return await self._chat(client, chat_id)  # an exact title of a chat
        try:
            return await _call(client.get_input_entity(chat_id))
        except FatalError:
            if not isinstance(chat_id, int) or not await self._accounts.load_dialogs(client):
                raise FatalError("Чат не найден: аккаунт должен состоять в этом чате") from None
        try:
            return await _call(client.get_input_entity(chat_id))
        except FatalError as error:
            raise FatalError("Чат не найден: аккаунт должен состоять в этом чате") from error

    async def _chat(self, client: TelegramClient, chat: int | str) -> Any:
        """Entity of a chat by its id, ``@username`` or exact title (as Aurora finds chats).

        Raises:
            FatalError: The account has no such chat.
        """
        if isinstance(chat, int) or str(chat).startswith("@") or str(chat) == "me":
            return await self._entity(client, chat)
        wanted = " ".join(str(chat).split()).casefold()

        async def find() -> Any:
            async for dialog in client.iter_dialogs():
                if " ".join((dialog.name or "").split()).casefold() == wanted:
                    return dialog.entity
            return None

        entity = await _call(find(), timeout=HISTORY_TIMEOUT)
        if entity is None:
            raise FatalError(
                f"У аккаунта нет чата «{str(chat)[:60]}»: укажите ID или точное название"
            )
        return entity

    async def history(
        self,
        client: TelegramClient,
        chat: int | str,
        since: datetime,
        limit: int,
        until: datetime | None = None,
        thread_id: int = 0,
    ) -> list[dict[str, Any]]:
        """Messages of a chat newer than ``since``, newest first (Bot API shape, ``text`` always).

        ``until`` — only older messages (``None`` — up to now); ``thread_id`` — only a topic of a
        forum or the comments of a channel post (TZ-aurora, этап 2).

        Raises:
            FatalError: The account has no such chat.
            RetryableError: Telegram is unavailable or asks to wait.
        """
        entity = await self._chat(client, chat)

        async def read() -> list[dict[str, Any]]:
            full = await client.get_entity(entity)
            out: list[dict[str, Any]] = []
            async for message in client.iter_messages(
                full, limit=limit, offset_date=until, reply_to=thread_id or None
            ):
                if message.date < since:
                    break
                if getattr(message, "action", None) is not None:
                    continue  # service messages: joined, pinned…
                payload = message_payload(message, full, message.sender)
                payload.setdefault("text", payload.get("caption", ""))
                out.append(payload)
            return out

        result: list[dict[str, Any]] = await _call(read(), timeout=HISTORY_TIMEOUT)
        return result

    async def chat_members(
        self, client: TelegramClient, chat: int | str, limit: int
    ) -> list[dict[str, Any]]:
        """Members of a group or a supergroup (Bot API ``User`` each), at most ``limit``.

        Raises:
            FatalError: The account has no such chat, or the group hides its members.
            RetryableError: Telegram is unavailable or asks to wait.
        """
        entity = await self._chat(client, chat)

        async def read() -> list[dict[str, Any]]:
            members: list[dict[str, Any]] = []
            async for user in client.iter_participants(entity, limit=limit):
                payload = _sender_payload(user)
                if payload is not None and not getattr(user, "deleted", False):
                    members.append(payload)
            return members

        try:
            result: list[dict[str, Any]] = await _call(read(), timeout=HISTORY_TIMEOUT)
        except FatalError as error:
            raise FatalError(
                f"Участники чата недоступны аккаунту: {error}. В группе со скрытыми участниками "
                "их видят только администраторы"
            ) from error
        return result

    async def ring(self, client: TelegramClient, person: int | str, seconds: int) -> bool:
        """Ring a person and hang up: the phone rings, there is no conversation (TZ-aurora, 13).

        The account calls, waits up to ``seconds`` for the person to pick up or decline, and
        ends the call at once (as Aurora does to wake up the one on duty).

        Returns:
            Whether the person picked up.

        Raises:
            FatalError: No such person, not a person, calls are forbidden by privacy.
            RetryableError: Telegram is unavailable or asks to wait.
        """
        try:
            entity = await self._entity(client, person)
        except FatalError as error:
            if isinstance(person, str):
                raise
            raise FatalError(
                "Человек не найден по ID: аккаунт должен знать его — переписка или общий чат, "
                "или укажите @username"
            ) from error
        try:
            user = utils.get_input_user(entity)
        except TypeError as error:
            raise FatalError("Позвонить можно только человеку, не чату") from error
        dh = await _call(client(GetDhConfigRequest(version=0, random_length=_DH_BYTES)))
        g_a_hash = await asyncio.to_thread(_g_a_hash, dh.p, dh.g, dh.random)
        states: asyncio.Queue[Any] = asyncio.Queue()

        async def on_call(update: Any) -> None:
            states.put_nowait(update.phone_call)

        handler = events.Raw(types.UpdatePhoneCall)
        client.add_event_handler(on_call, handler)
        try:
            call = (await _call(self._request_call(client, user, g_a_hash))).phone_call
            answered = await _answered(states, call.id, seconds)
            reason = (
                types.PhoneCallDiscardReasonHangup()
                if answered
                else types.PhoneCallDiscardReasonMissed()
            )
            peer = types.InputPhoneCall(id=call.id, access_hash=call.access_hash)
            try:
                await _call(client(DiscardCallRequest(peer, 0, reason, 0, video=False)))
            except BlockError:
                pass  # the person ended it first: nothing to hang up
            return answered
        finally:
            client.remove_event_handler(on_call, handler)

    @staticmethod
    async def _request_call(client: TelegramClient, user: Any, g_a_hash: bytes) -> Any:
        """``phone.requestCall``; privacy — its own words, not «forbidden to write».

        Raises:
            FatalError: The person forbade calls.
        """
        try:
            return await client(
                RequestCallRequest(
                    user_id=user,
                    g_a_hash=g_a_hash,
                    protocol=_CALL_PROTOCOL,
                    video=False,
                    random_id=secrets.randbelow(2**31),
                )
            )
        except errors.UserPrivacyRestrictedError as error:
            raise FatalError("Человек запретил звонить ему в настройках приватности") from error

    async def message_chain(
        self, client: TelegramClient, chat: int | str, message_id: int, depth: int
    ) -> list[dict[str, Any]]:
        """A message and the messages it answers, up to ``depth`` of them (TZ-aurora, этап 3).

        Returns:
            The message, the one it answers, … up to the first of the chain (Bot API shape,
            ``text`` always); empty — no such message. A deleted message ends the chain.

        Raises:
            FatalError: The account has no such chat.
            RetryableError: Telegram is unavailable or asks to wait.
        """
        entity = await self._chat(client, chat)

        async def read() -> list[dict[str, Any]]:
            full = await client.get_entity(entity)
            chain: list[dict[str, Any]] = []
            wanted: int | None = message_id
            while wanted and len(chain) <= depth:
                message = await client.get_messages(full, ids=wanted)
                if message is None or getattr(message, "action", None) is not None:
                    break
                payload = message_payload(message, full, message.sender)
                payload.setdefault("text", payload.get("caption", ""))
                chain.append(payload)
                wanted = message.reply_to_msg_id
            return chain

        result: list[dict[str, Any]] = await _call(read(), timeout=HISTORY_TIMEOUT)
        return result

    async def me(self, client: TelegramClient) -> AccountMe:
        """Who the account is.

        Raises:
            FatalError: The session is ended.
            RetryableError: Telegram is unavailable.
        """
        user = await _call(client.get_me())
        if user is None:
            raise FatalError("Сеанс аккаунта завершён: подключите аккаунт заново")
        return _me(user)

    async def send_message(
        self,
        client: TelegramClient,
        chat_id: int | str,
        text: str,
        reply_to_message_id: int | None = None,
        buttons: list[tuple[str, str]] | None = None,
        thread_id: int | None = None,
    ) -> int:
        """Send a plain text message from the account; ``thread_id`` — a topic (Telethon sends
        to a topic as a reply to its first message).

        Raises:
            FatalError: Buttons (only bots send them), no chat, Telegram rejected the request.
            RetryableError: Telegram is unavailable or asks to wait.
        """
        if buttons:
            raise FatalError("Кнопки под сообщением отправляет только бот: выберите бота")
        entity = await self._entity(client, chat_id)
        message = await _call(
            client.send_message(
                entity,
                text,
                reply_to=reply_to_message_id or thread_id,
                parse_mode=None,
                link_preview=False,
            )
        )
        return int(message.id)

    async def _message(self, client: TelegramClient, file_id: str) -> Any:
        """Message with the file of an account.

        Raises:
            FatalError: Not a file of an account, or the message is gone.
        """
        chat_id, message_id = _parse_file_id(file_id)
        entity = await self._entity(client, chat_id)
        message = await _call(client.get_messages(entity, ids=message_id))
        if message is None or message.media is None:
            raise FatalError("Файл не найден: сообщение с ним удалено")
        return message

    async def send_photo(
        self,
        client: TelegramClient,
        chat_id: int | str,
        photo: str | bytes,
        caption: str = "",
        thread_id: int | None = None,
    ) -> int:
        """Send a photo the account received (``tgu:`` id), or a JPEG file (a screenshot).

        Raises:
            FatalError: Not a photo of this account, no chat, Telegram rejected the request.
            RetryableError: Telegram is unavailable or asks to wait.
        """
        media: Any
        if isinstance(photo, bytes):
            media = io.BytesIO(photo)
            media.name = PHOTO_FILENAME  # Telethon takes the kind of the file from its name
        else:
            media = (await self._message(client, photo)).media
        entity = await self._entity(client, chat_id)
        sent = await _call(
            client.send_file(
                entity, media, caption=caption or None, parse_mode=None, reply_to=thread_id
            ),
            timeout=DOWNLOAD_TIMEOUT,
        )
        return int(sent.id)

    async def edit_message_text(
        self, client: TelegramClient, chat_id: int | str, message_id: int, text: str
    ) -> None:
        """Change the text of a message of the account.

        Raises:
            FatalError: No such message of the account.
            RetryableError: Telegram is unavailable or asks to wait.
        """
        entity = await self._entity(client, chat_id)
        try:
            await _call(client.edit_message(entity, message_id, text, parse_mode=None))
        except FatalError as error:
            if isinstance(error.__cause__, errors.MessageNotModifiedError):
                return  # the same text: nothing to change
            if isinstance(
                error.__cause__, (errors.MessageIdInvalidError, errors.MessageAuthorRequiredError)
            ):
                raise FatalError(
                    "Сообщение не найдено: менять можно только сообщения этого аккаунта"
                ) from error
            raise

    async def delete_message(
        self, client: TelegramClient, chat_id: int | str, message_id: int
    ) -> None:
        """Delete a message (for everybody, if the account may).

        Raises:
            FatalError: No such message or no right to delete it.
            RetryableError: Telegram is unavailable or asks to wait.
        """
        entity = await self._entity(client, chat_id)
        affected = await _call(client.delete_messages(entity, [message_id], revoke=True))
        if not any(getattr(a, "pts_count", 0) for a in affected or []):
            raise FatalError("Не удалось удалить: сообщения нет или у аккаунта нет права удалять")

    async def set_reaction(
        self, client: TelegramClient, chat_id: int | str, message_id: int, emoji: str
    ) -> None:
        """Put a reaction of the account on a message; an empty emoji removes it.

        Raises:
            FatalError: Telegram rejected the reaction.
            RetryableError: Telegram is unavailable or asks to wait.
        """
        entity = await self._entity(client, chat_id)
        reaction = [types.ReactionEmoji(emoticon=emoji)] if emoji else []
        try:
            await _call(
                client(SendReactionRequest(peer=entity, msg_id=message_id, reaction=reaction))
            )
        except FatalError as error:
            if isinstance(error.__cause__, errors.ReactionInvalidError):
                raise FatalError(
                    f"Telegram не принимает реакцию «{emoji}»: выберите другую"
                ) from error
            raise

    async def copy_message(
        self, client: TelegramClient, chat_id: int | str, from_chat_id: int | str, message_id: int
    ) -> int:
        """Copy a message to another chat, without «Переслано от».

        Raises:
            FatalError: No such message or chat.
            RetryableError: Telegram is unavailable or asks to wait.
        """
        target = await self._entity(client, chat_id)
        source = await self._entity(client, from_chat_id)
        sent = await _call(client.forward_messages(target, message_id, source, drop_author=True))
        first = sent[0] if isinstance(sent, list) else sent
        if first is None:
            raise FatalError("Сообщение не найдено")
        return int(first.id)

    async def download_file(self, client: TelegramClient, file_id: str) -> bytes:
        """Content of a file the account received (``tgu:`` id), up to 20 MB.

        Raises:
            FatalError: Not a file of this account, it is gone or too big.
            RetryableError: Telegram is unavailable.
        """
        message = await self._message(client, file_id)
        size = getattr(getattr(message, "file", None), "size", 0) or 0
        if size > MAX_DOWNLOAD:
            raise FatalError("Файл больше 20 МБ")
        data = await _call(client.download_media(message, file=bytes), timeout=DOWNLOAD_TIMEOUT)
        if not isinstance(data, bytes):
            raise FatalError("Файл не найден: сообщение с ним удалено")
        return data


class TelegramLogin:
    """Login of an account by the phone, the code from Telegram and the 2FA password.

    Every step is its own short connection: the state between steps is the session string
    (the code must be checked with the same auth key it was sent to).
    """

    async def _with(
        self,
        api_id: int,
        api_hash: str,
        session: str,
        action: Callable[[TelegramClient], Awaitable[T]],
    ) -> T:
        client = _client(api_id, api_hash, session, updates=False)
        try:
            await _call(client.connect())
            return await action(client)
        finally:
            await client.disconnect()

    async def send_code(self, api_id: int, api_hash: str, phone: str) -> AccountLogin:
        """Ask Telegram to send the login code (to the app, or by SMS).

        Raises:
            FatalError: Wrong api_id/api_hash or phone, the number is banned.
            RetryableError: Telegram is unavailable or asks to wait.
        """

        async def action(client: TelegramClient) -> AccountLogin:
            try:
                sent = await _call(client.send_code_request(phone))
            except FatalError as error:
                if isinstance(error.__cause__, errors.PhoneNumberInvalidError):
                    raise FatalError(
                        "Неверный номер телефона: укажите его с кодом страны"
                    ) from error
                raise
            return AccountLogin(client.session.save(), sent.phone_code_hash)

        return await self._with(api_id, api_hash, "", action)

    async def sign_in(
        self, api_id: int, api_hash: str, login: AccountLogin, phone: str, code: str
    ) -> tuple[str, AccountMe]:
        """Check the code.

        Returns:
            Session of the account and who it is.

        Raises:
            PasswordNeeded: The account has a 2FA password.
            FatalError: Wrong or expired code.
            RetryableError: Telegram is unavailable or asks to wait.
        """

        async def action(client: TelegramClient) -> tuple[str, AccountMe]:
            try:
                user = await _call(
                    client.sign_in(phone, code.strip(), phone_code_hash=login.phone_code_hash)
                )
            except FatalError as error:
                cause = error.__cause__
                if isinstance(cause, errors.SessionPasswordNeededError):
                    hint = await self._hint(client)
                    raise PasswordNeeded(client.session.save(), hint) from error
                if isinstance(cause, (errors.PhoneCodeInvalidError, errors.PhoneCodeEmptyError)):
                    raise FatalError("Неверный код: проверьте его в Telegram") from error
                if isinstance(cause, errors.PhoneCodeExpiredError):
                    raise FatalError("Код устарел: начните вход заново") from error
                if isinstance(cause, errors.PhoneNumberUnoccupiedError):
                    raise FatalError("На этот номер нет аккаунта Telegram") from error
                raise
            if not isinstance(user, types.User):
                raise FatalError("Telegram не завершил вход: начните заново")
            return client.session.save(), _me(user)

        return await self._with(api_id, api_hash, login.session, action)

    async def check_password(
        self, api_id: int, api_hash: str, session: str, password: str
    ) -> tuple[str, AccountMe]:
        """Check the 2FA password after the code.

        Returns:
            Session of the account and who it is.

        Raises:
            FatalError: Wrong password.
            RetryableError: Telegram is unavailable or asks to wait.
        """

        async def action(client: TelegramClient) -> tuple[str, AccountMe]:
            try:
                user = await _call(client.sign_in(password=password))
            except FatalError as error:
                if isinstance(error.__cause__, errors.PasswordHashInvalidError):
                    raise FatalError("Неверный пароль двухэтапной проверки") from error
                raise
            if not isinstance(user, types.User):
                raise FatalError("Telegram не завершил вход: начните заново")
            return client.session.save(), _me(user)

        return await self._with(api_id, api_hash, session, action)

    async def me(self, api_id: int, api_hash: str, session: str) -> AccountMe:
        """Who the account of a saved session is: the check of the credential.

        Raises:
            FatalError: The session is ended or the account is banned.
            RetryableError: Telegram is unavailable.
        """

        async def action(client: TelegramClient) -> AccountMe:
            if not await _call(client.is_user_authorized()):
                raise FatalError(
                    "Сеанс аккаунта завершён (выход в «Активных сеансах» или новый вход): "
                    "подключите аккаунт заново"
                )
            user = await _call(client.get_me())
            return _me(user)

        return await self._with(api_id, api_hash, session, action)

    async def log_out(self, api_id: int, api_hash: str, session: str) -> None:
        """End the session in Telegram (the credential is deleted). Errors are ignored."""

        async def action(client: TelegramClient) -> None:
            await _call(client.log_out())

        try:
            await self._with(api_id, api_hash, session, action)
        except BlockError as error:
            logger.info(
                "Telegram account log out failed.", extra={"context": {"error": error.message}}
            )

    @staticmethod
    async def _hint(client: TelegramClient) -> str:
        """Hint of the 2FA password, empty if Telegram does not tell it."""
        try:
            password = await _call(client(GetPasswordRequest()))
        except BlockError:
            return ""
        return str(getattr(password, "hint", "") or "")
