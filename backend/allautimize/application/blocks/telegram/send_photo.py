"""Action ``telegram.send_photo``: send a photo from a bot of the user (Р14)."""

import re
from typing import ClassVar

from pydantic import Field

from allautimize.application.blocks.base import (
    BlockOutput,
    BlockResult,
    ExecutionContext,
    TelegramClient,
    template_field,
)
from allautimize.application.blocks.telegram.base import (
    TelegramActionBlock,
    TelegramBotSettings,
    chat_field,
    person_field,
    target_chat,
    to_field,
)
from allautimize.application.blocks.telegram.send_message import thread_of
from allautimize.application.models.app.browser import is_screenshot

__all__ = ["SendPhoto", "SendPhotoSettings", "SendPhotoOutput"]

#: re.Pattern: numeric chat id (groups are negative).
_NUMERIC_CHAT = re.compile(r"^-?\d+$")
#: int: Telegram limit of a photo caption.
MAX_CAPTION = 1024


class SendPhotoSettings(TelegramBotSettings):
    """Settings of ``telegram.send_photo``."""

    to: str = to_field()
    chat_id: str = chat_field("ID чата", ["{{ n1.message.chat.id }}"])
    person: str = person_field()
    photo: str = template_field(
        "Фото (file_id или скриншот)",
        min_length=1,
        examples=["{{ n1.photo.file_id }}", "{{ n2.screenshot }}"],
        description=(
            "Фото, которое этот бот получил раньше (из триггера или «Ждать сообщение»), "
            "или скриншот «Действий на сайте» этого же запуска"
        ),
    )
    caption: str = template_field("Подпись", default="", max_length=MAX_CAPTION)
    # Optional, so the version stays 1: a topic of a supergroup (TZ-controls, этап 1).
    thread_id: str = template_field(
        "Топик (ID, пусто — общий чат)",
        default="",
        examples=["{{ n1.message.thread_id }}"],
        description="Топик супергруппы или ветка комментариев к посту канала",
    )


class SendPhotoOutput(BlockOutput):
    """Output of ``telegram.send_photo``."""

    message_id: int = Field(title="ID отправленного сообщения")


class SendPhoto(TelegramActionBlock[SendPhotoSettings, SendPhotoOutput]):
    """Sends a photo the bot received before, with a caption."""

    type: ClassVar[str] = "telegram.send_photo"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"thread_id"})
    title: ClassVar[str] = "Отправить фото в Telegram"
    description: ClassVar[str] = (
        "Отправляет фото от имени бота или аккаунта: например, полученное в чате."
    )
    Settings = SendPhotoSettings
    Output = SendPhotoOutput

    async def call(
        self, bot: TelegramClient, settings: SendPhotoSettings, ctx: ExecutionContext
    ) -> BlockResult[SendPhotoOutput]:
        """Send the photo.

        Raises:
            FatalError: Telegram rejected the request (no chat, file_id of another bot…).
            RetryableError: Telegram is unavailable.
        """
        chat_id = await target_chat(bot, settings.to, settings.chat_id, settings.person, ctx)
        photo: str | bytes = settings.photo.strip()
        if is_screenshot(str(photo)):
            photo = await ctx.photo(str(photo))
        thread = thread_of(settings.thread_id)
        extra = {"thread_id": thread} if thread is not None else {}
        message_id = await bot.send_photo(chat_id, photo, settings.caption, **extra)
        return BlockResult(SendPhotoOutput(message_id=message_id))
