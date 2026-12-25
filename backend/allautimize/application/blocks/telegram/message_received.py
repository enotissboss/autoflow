"""Trigger ``telegram.message_received``: a bot of the user got a message.

v1 — text messages; v2 — text or photo, a condition on the text (Р5), the photo in the output.
v3 — only the bot and the chats: the content and the text are checked by condition blocks.
Old versions stay in the registry: their nodes keep working.
"""

from datetime import datetime
from typing import ClassVar

from pydantic import Field, ValidationError, field_validator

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
]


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


class TelegramMessage(BlockOutput):
    """Message: the part of a Telegram ``Message`` the schemas use."""

    message_id: int
    text: str = Field(default="", description="Текст или подпись к файлу")
    date: datetime
    chat: TelegramChat
    # Not optional, so the form hints see its fields; channel posts have no author (id 0).
    from_: TelegramUser = Field(default_factory=lambda: TelegramUser(id=0), alias="from")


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

    def matches(
        self, settings: MessageReceivedSettings, event: TriggerEvent
    ) -> MessageReceivedOutput | None:
        """Filter a message by chats and «only text».

        ``event.payload`` is a Telegram Bot API ``Message`` object (JSON) of the bot
        of ``settings.credential_id``.
        """
        if event.kind != TriggerKind.TELEGRAM_MESSAGE:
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

    def matches(
        self, settings: MessageReceivedV2Settings, event: TriggerEvent
    ) -> MessageReceivedV2Output | None:
        """Filter a message by chats, content type and the condition on the text."""
        output = _message_output(event)
        if output is None or not _chat_allowed(settings, output.message.chat.id):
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


class MessageReceivedV3(TriggerBlock[MessageReceivedV3Settings, MessageReceivedV2Output]):
    """Starts the automation on every message the bot gets in the chosen chats."""

    type: ClassVar[str] = "telegram.message_received"
    version: ClassVar[int] = 3
    title: ClassVar[str] = "Сообщение в Telegram"
    description: ClassVar[str] = (
        "Запускает автоматизацию, когда бот или аккаунт получает сообщение в выбранных чатах."
    )
    credential_type: ClassVar[str | None] = TELEGRAM_CREDENTIAL
    trigger_kind: ClassVar[TriggerKind] = TriggerKind.TELEGRAM_MESSAGE
    Settings = MessageReceivedV3Settings
    # The output is the same as of v2: templates {{ n1.text }} keep working after the split.
    Output = MessageReceivedV2Output

    def matches(
        self, settings: MessageReceivedV3Settings, event: TriggerEvent
    ) -> MessageReceivedV2Output | None:
        """Any chat message of the chosen chats."""
        output = _message_output(event)
        if output is None or not _chat_allowed(settings, output.message.chat.id):
            return None
        return output


def _message_output(event: TriggerEvent) -> MessageReceivedV2Output | None:
    """Message, its text or caption and the biggest photo; ``None`` — not a chat message."""
    if event.kind != TriggerKind.TELEGRAM_MESSAGE:
        return None
    raw = dict(event.payload)
    text = str(raw.get("text") or raw.get("caption") or "")
    raw["text"] = text
    sizes = raw.get("photo") or []
    try:
        message = TelegramMessage.model_validate(raw)
        photo = (
            TelegramPhoto.model_validate(max(sizes, key=lambda p: p["width"] * p["height"]))
            if sizes
            else TelegramPhoto()
        )
    except (ValidationError, KeyError, TypeError):
        return None  # not a chat message (service update without chat or date)
    return MessageReceivedV2Output(message=message, text=text, has_photo=bool(sizes), photo=photo)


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
