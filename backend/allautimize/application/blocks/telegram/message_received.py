"""Trigger ``telegram.message_received``: a bot of the user got a message.

v1 — text messages; v2 — text or photo, a condition on the text (Р5), the photo in the output.
v3 — only the bot and the chats: the content and the text are checked by condition blocks.
Old versions stay in the registry: their nodes keep working.
"""

from datetime import datetime
from typing import Any, ClassVar

from pydantic import Field, ValidationError, field_validator, model_validator

from allautimize.application.blocks.base import (
    BlockOutput,
    TriggerBlock,
    TriggerEvent,
    TriggerKind,
    choice_field,
)
from allautimize.application.blocks.telegram.base import TELEGRAM_CREDENTIAL, TelegramBotSettings

__all__ = [
    "MessageReceived",
    "MessageReceivedSettings",
    "MessageReceivedOutput",
    "TelegramMessage",
    "MessageReceivedV2",
    "MessageReceivedV2Settings",
    "MessageReceivedV2Output",
    "MessageReceivedV3",
    "MessageReceivedV3Settings",
    "TelegramReply",
    "TelegramDocument",
    "TelegramMedia",
    "TelegramReaction",
    "MEDIA_KINDS",
    "IS_EDIT",
    "message_link",
    "ALBUM_PARTS",
]

#: tuple[str, ...]: Keys of a Bot API ``Message`` with a video, a round video or a voice,
#: in the order they are checked (an animation of the Bot API also has a ``document``).
MEDIA_KINDS = ("video_note", "video", "animation", "voice")
#: str: Key of a Bot API ``Message`` the listener sets on an edited message (TZ-aurora, этап 4).
IS_EDIT = "is_edit"


class MessageReceivedSettings(TelegramBotSettings):
    """Settings of ``telegram.message_received``."""

    chat_ids: list[int] = Field(default_factory=list, title="Чаты (пусто — все)")
    only_text: bool = Field(default=True, title="Только текстовые сообщения")


class TelegramChat(BlockOutput):
    """Chat of the message."""

    id: int
    type: str = ""
    title: str = Field(default="", description="Название группы или канала")


class TelegramUser(BlockOutput):
    """Author of the message."""

    id: int
    username: str = ""
    first_name: str = ""


class TelegramReply(BlockOutput):
    """Message the message answers (or the pinned one): id, text and author."""

    message_id: int = Field(default=0, description="0 — не ответ")
    text: str = Field(default="", description="Текст или подпись")
    from_: TelegramUser = Field(default_factory=lambda: TelegramUser(id=0), alias="from")


class TelegramDocument(BlockOutput):
    """File of the message (a picture sent as a file, a table…)."""

    file_id: str = Field(default="", description="Для скачивания и отправки")
    file_name: str = ""
    mime_type: str = ""
    is_image: bool = Field(default=False, description="Картинка, присланная файлом")


class TelegramMedia(BlockOutput):
    """Round video, video, animation or voice of the message (TZ-aurora, этап 1)."""

    file_id: str = Field(default="", description="Для скачивания и отправки")
    duration: int = Field(default=0, description="Длительность, секунд")
    mime_type: str = ""


class TelegramReaction(BlockOutput):
    """Reaction on the message: an emoji, how many put it, whether the account did."""

    emoji: str = ""
    count: int = 0
    mine: bool = Field(default=False, description="Поставил этот аккаунт")


class TelegramMessage(BlockOutput):
    """Message: the part of a Telegram ``Message`` the schemas use.

    Built from a Bot API ``Message`` (JSON): the bot gets it so, an account is converted to
    it (``clients/telegram_user.py``). The fields after ``from`` are optional: old schemas and
    saved runs without them keep working (TZ-controls, этап 1).
    """

    message_id: int
    text: str = Field(default="", description="Текст или подпись к файлу")
    date: datetime
    chat: TelegramChat
    # Not optional, so the form hints see its fields; channel posts have no author (id 0).
    from_: TelegramUser = Field(default_factory=lambda: TelegramUser(id=0), alias="from")
    reply_to: TelegramReply = Field(
        default_factory=TelegramReply, description="На какое сообщение ответили"
    )
    thread_id: int = Field(
        default=0, description="Топик или ветка комментариев к посту канала (0 — нет)"
    )
    is_channel_post: bool = Field(
        default=False, description="Пост канала, который сам пришёл в группу обсуждения"
    )
    sender_chat: TelegramChat = Field(
        default_factory=lambda: TelegramChat(id=0), description="Канал, от имени которого пишут"
    )
    media_group_id: str = Field(default="", description="Альбом (пусто — не альбом)")
    document: TelegramDocument = Field(default_factory=TelegramDocument)
    pinned: TelegramReply = Field(
        default_factory=TelegramReply, description="Сообщение, которое закрепили"
    )
    # Optional, so the versions stay (TZ-aurora, этап 1).
    content: str = Field(
        default="",
        description=(
            "Что пришло: text, photo, video_note (кружок), video, animation (гифка), voice, "
            "document (файл); пусто — другое"
        ),
    )
    media: TelegramMedia = Field(
        default_factory=TelegramMedia, description="Кружок, видео, гифка или голосовое"
    )
    link: str = Field(default="", description="Ссылка на сообщение (в личном чате — пусто)")
    reactions: list[TelegramReaction] = Field(
        default_factory=list, description="Реакции (видит только аккаунт)"
    )
    is_edit: bool = Field(default=False, description="Пришло как изменение сообщения")

    @model_validator(mode="before")
    @classmethod
    def _from_bot_api(cls, data: Any) -> Any:
        """Fields of a Bot API ``Message`` in the shape of this model."""
        if not isinstance(data, dict):
            return data
        data = dict(data)
        kind = next((k for k in MEDIA_KINDS if isinstance(data.get(k), dict)), "")
        if "media" not in data and kind:
            data["media"] = data[kind]
        if "content" not in data:
            data["content"] = _content(data, kind)
        if "link" not in data and isinstance(data.get("chat"), dict):
            data["link"] = message_link(data["chat"], data.get("message_id"))
        if "reply_to" not in data and isinstance(data.get("reply_to_message"), dict):
            data["reply_to"] = _short(data["reply_to_message"])
        if "pinned" not in data and isinstance(data.get("pinned_message"), dict):
            data["pinned"] = _short(data["pinned_message"])
        if "thread_id" not in data and isinstance(data.get("message_thread_id"), int):
            data["thread_id"] = data["message_thread_id"]
        if "is_channel_post" not in data:
            data["is_channel_post"] = bool(data.get("is_automatic_forward"))
        document = data.get("document")
        if isinstance(document, dict) and "is_image" not in document:
            mime = str(document.get("mime_type") or "")
            data["document"] = {**document, "is_image": mime.startswith("image/")}
        return data


def _content(data: dict[str, Any], media_kind: str) -> str:
    """What a Bot API ``Message`` has: a photo, a media of :data:`MEDIA_KINDS`, a file or a text."""
    if data.get("photo"):
        return "photo"
    if media_kind:
        return media_kind
    if isinstance(data.get("document"), dict):
        return "document"
    return "text" if data.get("text") or data.get("caption") else ""


def message_link(chat: dict[str, Any], message_id: Any) -> str:
    """Link to a message of a group or a channel; a private chat or a basic group has none.

    Args:
        chat: Bot API ``Chat``: ``id``, ``type`` and ``username`` of a public chat.
        message_id: Id of the message.

    Returns:
        ``https://t.me/<username>/<id>`` or ``https://t.me/c/<id without -100>/<id>``; ``""``.
    """
    if not isinstance(message_id, int) or message_id <= 0 or chat.get("type") == "private":
        return ""
    username = str(chat.get("username") or "")
    if username:
        return f"https://t.me/{username}/{message_id}"
    chat_id = str(chat.get("id") or "")
    if chat_id.startswith("-100") and len(chat_id) > 4:
        return f"https://t.me/c/{chat_id[4:]}/{message_id}"
    return ""


def _short(message: dict[str, Any]) -> dict[str, Any]:
    """Id, text (or caption) and author of a nested Bot API message."""
    return {
        "message_id": message.get("message_id", 0),
        "text": str(message.get("text") or message.get("caption") or ""),
        "from": message.get("from") or {"id": 0},
    }


class MessageReceivedOutput(BlockOutput):
    """Output of ``telegram.message_received``."""

    message: TelegramMessage


class MessageReceived(TriggerBlock[MessageReceivedSettings, MessageReceivedOutput]):
    """Starts the automation when the bot receives a message."""

    type: ClassVar[str] = "telegram.message_received"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Сообщение в Telegram"
    description: ClassVar[str] = "Запускает автоматизацию, когда бот получает сообщение в чате."
    credential_type: ClassVar[str | None] = TELEGRAM_CREDENTIAL
    trigger_kind: ClassVar[TriggerKind] = TriggerKind.TELEGRAM_MESSAGE
    Settings = MessageReceivedSettings
    Output = MessageReceivedOutput
    history_fields: ClassVar[frozenset[str]] = frozenset(
        {
            "message.chat.title",
            "message.chat.type",
            "message.content",
            "message.date",
            "message.sender_chat.title",
        }
    )

    def matches(
        self, settings: MessageReceivedSettings, event: TriggerEvent
    ) -> MessageReceivedOutput | None:
        """Filter a message by chats and «only text».

        ``event.payload`` is a Telegram Bot API ``Message`` object (JSON) of the bot
        of ``settings.credential_id``.
        """
        if event.kind != TriggerKind.TELEGRAM_MESSAGE or event.payload.get(IS_EDIT):
            return None
        raw = dict(event.payload)
        has_text = bool(raw.get("text"))
        raw.setdefault("text", raw.get("caption", ""))
        try:
            output = MessageReceivedOutput.model_validate({"message": raw})
        except ValidationError:
            return None  # not a chat message (service update without chat or date)
        if settings.chat_ids and output.message.chat.id not in settings.chat_ids:
            return None
        if settings.only_text and not has_text:
            return None
        return output


#: dict[str, str]: Type of the message content → title in the form.
_CONTENT_CHOICES = {"any": "Любое", "text": "Только текст", "photo": "Только фото"}
#: dict[str, str]: Events of v3 → title in the form («all» — as before: pins too).
_EVENT_CHOICES = {
    "all": "Все (сообщения и закрепления)",
    "messages": "Только сообщения",
    "pinned": "Только закрепления",
    "edits": "Только изменения сообщений",
    "messages_and_edits": "Сообщения и их изменения",
}
#: frozenset[str]: Events of v3 that take edits (the others, as before, do not).
_EDIT_EVENTS = frozenset({"edits", "messages_and_edits"})
#: dict[str, str]: Kind of message of v3 → title in the form.
_KIND_CHOICES = {
    "all": "Любые",
    "replies": "Только ответы на сообщения",
    "channel_posts": "Только посты канала в группе обсуждения",
}
#: dict[str, str]: Albums of v3 → title in the form.
_ALBUM_CHOICES = {
    "split": "Каждое фото — отдельный запуск",
    "join": "Весь альбом — один запуск (все фото в «Все фото»)",
}
#: dict[str, str]: Condition on the text (Р5) → title in the form.
_CONDITION_CHOICES = {
    "none": "Без условия",
    "contains": "Содержит",
    "equals": "Равно",
    "starts_with": "Начинается с",
}


class MessageReceivedV2Settings(TelegramBotSettings):
    """Settings of ``telegram.message_received`` v2: chats, content type, condition on the text."""

    chat_ids: list[int] = Field(default_factory=list, title="Чаты (пусто — все)")
    # Optional, so the block version stays 2: old settings without it mean "no exclusions".
    exclude_chat_ids: list[int] = Field(default_factory=list, title="Кроме чатов")
    content: str = choice_field("Тип сообщения", _CONTENT_CHOICES, "any")
    condition: str = choice_field("Условие на текст или подпись", _CONDITION_CHOICES, "none")
    text: str = Field(default="", title="Текст условия")
    case_sensitive: bool = Field(default=False, title="Учитывать регистр")

    @field_validator("content")
    @classmethod
    def _known_content(cls, value: str) -> str:
        if value not in _CONTENT_CHOICES:
            raise ValueError("Выберите тип сообщения из списка")
        return value

    @field_validator("condition")
    @classmethod
    def _known_condition(cls, value: str) -> str:
        if value not in _CONDITION_CHOICES:
            raise ValueError("Выберите условие из списка")
        return value


class TelegramPhoto(BlockOutput):
    """The biggest size of a photo of the message."""

    file_id: str = Field(default="", description="Для отправки и скачивания фото")
    file_unique_id: str = ""
    width: int = 0
    height: int = 0


class MessageReceivedV2Output(BlockOutput):
    """Output of ``telegram.message_received`` v2."""

    message: TelegramMessage
    text: str = Field(default="", title="Текст или подпись к фото")
    has_photo: bool = Field(default=False, title="В сообщении есть фото")
    # Not optional, so the form hints see its fields; without a photo the fields are empty.
    photo: TelegramPhoto = Field(default_factory=TelegramPhoto, title="Фото")
    # Optional, so v2/v3 stay: an album comes as one message (TZ-controls, этап 1).
    photos: list[TelegramPhoto] = Field(
        default_factory=list, title="Все фото", description="Фото альбома по порядку (или одно)"
    )
    message_ids: list[int] = Field(
        default_factory=list, title="ID сообщений", description="Все сообщения альбома (или одно)"
    )


class MessageReceivedV2(TriggerBlock[MessageReceivedV2Settings, MessageReceivedV2Output]):
    """Starts the automation when the bot receives a message: text, photo, by a condition."""

    type: ClassVar[str] = "telegram.message_received"
    version: ClassVar[int] = 2
    title: ClassVar[str] = "Сообщение в Telegram"
    description: ClassVar[str] = (
        "Запускает автоматизацию, когда бот получает сообщение: текст или фото, "
        "с условием на текст."
    )
    credential_type: ClassVar[str | None] = TELEGRAM_CREDENTIAL
    trigger_kind: ClassVar[TriggerKind] = TriggerKind.TELEGRAM_MESSAGE
    Settings = MessageReceivedV2Settings
    Output = MessageReceivedV2Output
    history_fields: ClassVar[frozenset[str]] = frozenset(
        {
            "message.chat.title",
            "message.chat.type",
            "message.content",
            "message.date",
            "message.sender_chat.title",
            "message_ids",
        }
    )

    def matches(
        self, settings: MessageReceivedV2Settings, event: TriggerEvent
    ) -> MessageReceivedV2Output | None:
        """Filter a message by chats, content type and the condition on the text."""
        output = _message_output(event)
        if (
            output is None
            or output.message.is_edit
            or not _chat_allowed(settings, output.message.chat.id)
        ):
            return None
        if settings.content == "text" and (output.has_photo or not output.text):
            return None
        if settings.content == "photo" and not output.has_photo:
            return None
        if not _text_fits(settings, output.text):
            return None
        return output


class MessageReceivedV3Settings(TelegramBotSettings):
    """Settings of ``telegram.message_received`` v3: only the bot and where to listen.

    The content type and the text are checked by the conditions «Что в сообщении» and
    «Сравнить текст» (ТЗ «блоки редактора», этап Б).
    """

    chat_ids: list[int] = Field(default_factory=list, title="Чаты (пусто — все)")
    exclude_chat_ids: list[int] = Field(default_factory=list, title="Кроме чатов")
    # Optional, so the version stays 3; the defaults keep the old behaviour (TZ-controls, этап 1).
    events: str = choice_field("Какие события", _EVENT_CHOICES, "all")
    kind: str = choice_field("Какие сообщения", _KIND_CHOICES, "all")
    thread_id: int = Field(
        default=0,
        title="Только в топике или ветке (ID, 0 — везде)",
        description="ID топика супергруппы или поста канала в группе обсуждения",
    )
    # «split» — as before: every photo of an album is a run; the listener reads this setting.
    albums: str = choice_field("Альбом", _ALBUM_CHOICES, "split")
    # The listener reads it too: one more request to Telegram per reply (TZ-aurora, этап 3).
    fill_reply: bool = Field(
        default=False,
        title="Аккаунт: текст и автор сообщения, на которое ответили",
        description="Бот получает их сам; аккаунту нужен ещё один запрос на каждый ответ",
    )

    @field_validator("albums")
    @classmethod
    def _known_albums(cls, value: str) -> str:
        if value not in _ALBUM_CHOICES:
            raise ValueError("Выберите, как запускать по альбому")
        return value

    @field_validator("events")
    @classmethod
    def _known_events(cls, value: str) -> str:
        if value not in _EVENT_CHOICES:
            raise ValueError("Выберите события из списка")
        return value

    @field_validator("kind")
    @classmethod
    def _known_kind(cls, value: str) -> str:
        if value not in _KIND_CHOICES:
            raise ValueError("Выберите сообщения из списка")
        return value


class MessageReceivedV3(TriggerBlock[MessageReceivedV3Settings, MessageReceivedV2Output]):
    """Starts the automation on every message the bot gets in the chosen chats."""

    type: ClassVar[str] = "telegram.message_received"
    version: ClassVar[int] = 3
    advanced_fields: ClassVar[frozenset[str]] = frozenset(
        {"events", "thread_id", "albums", "fill_reply"}
    )
    title: ClassVar[str] = "Сообщение в Telegram"
    description: ClassVar[str] = (
        "Запускает автоматизацию, когда бот или аккаунт получает сообщение в выбранных чатах."
    )
    credential_type: ClassVar[str | None] = TELEGRAM_CREDENTIAL
    trigger_kind: ClassVar[TriggerKind] = TriggerKind.TELEGRAM_MESSAGE
    Settings = MessageReceivedV3Settings
    # The output is the same as of v2: templates {{ n1.text }} keep working after the split.
    Output = MessageReceivedV2Output
    history_fields: ClassVar[frozenset[str]] = frozenset(
        {
            "message.chat.title",
            "message.chat.type",
            "message.content",
            "message.date",
            "message.sender_chat.title",
            "message_ids",
        }
    )

    def matches(
        self, settings: MessageReceivedV3Settings, event: TriggerEvent
    ) -> MessageReceivedV2Output | None:
        """A message of the chosen chats, events, kind and topic."""
        output = _message_output(event)
        if output is None or not _chat_allowed(settings, output.message.chat.id):
            return None
        message = output.message
        if not _event_fits(settings.events, message):
            return None
        if settings.kind == "replies" and message.reply_to.message_id == 0:
            return None
        if settings.kind == "channel_posts" and not message.is_channel_post:
            return None
        if settings.thread_id and message.thread_id != settings.thread_id:
            return None
        return output


def _event_fits(events: str, message: TelegramMessage) -> bool:
    """«Какие события» of v3: messages, pins, edits."""
    if message.is_edit:
        return events in _EDIT_EVENTS
    pinned = message.pinned.message_id != 0
    if events == "pinned":
        return pinned
    if events == "edits":
        return False
    return not pinned or events == "all"


def _message_output(event: TriggerEvent) -> MessageReceivedV2Output | None:
    """Message, its text or caption and the biggest photo; ``None`` — not a chat message."""
    if event.kind != TriggerKind.TELEGRAM_MESSAGE:
        return None
    raw = dict(event.payload)
    text = str(raw.get("text") or raw.get("caption") or "")
    raw["text"] = text
    # An album is one message (the listener joins its parts, ``ALBUM_PARTS``).
    parts = raw.get(ALBUM_PARTS) or [raw]
    try:
        message = TelegramMessage.model_validate(raw)
        photos = [_biggest(part["photo"]) for part in parts if part.get("photo")]
        ids = [int(part["message_id"]) for part in parts]
    except (ValidationError, KeyError, TypeError, ValueError):
        return None  # not a chat message (service update without chat or date)
    return MessageReceivedV2Output(
        message=message,
        text=text,
        has_photo=bool(photos),
        photo=photos[0] if photos else TelegramPhoto(),
        photos=photos,
        message_ids=ids,
    )


#: str: Key of a joined album in a Bot API message: its parts (Bot API messages) by order.
ALBUM_PARTS = "album_parts"


def _biggest(sizes: list[dict[str, Any]]) -> TelegramPhoto:
    """The biggest size of a photo."""
    return TelegramPhoto.model_validate(max(sizes, key=lambda p: p["width"] * p["height"]))


def _chat_allowed(
    settings: MessageReceivedV2Settings | MessageReceivedV3Settings, chat_id: int
) -> bool:
    """Only the chosen chats (empty — all), never the excluded ones."""
    if settings.chat_ids and chat_id not in settings.chat_ids:
        return False
    return chat_id not in settings.exclude_chat_ids


def _text_fits(settings: MessageReceivedV2Settings, text: str) -> bool:
    """Condition on the text (Р5): contains / equals / starts with, without regular expressions."""
    if settings.condition == "none":
        return True
    value, expected = text, settings.text
    if not settings.case_sensitive:
        value, expected = value.casefold(), expected.casefold()
    if settings.condition == "contains":
        return expected in value
    if settings.condition == "equals":
        return value == expected
    return value.startswith(expected)
