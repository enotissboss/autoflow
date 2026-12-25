"""Condition ``condition.message_content`` («Что в сообщении»): text, photo, photo with a caption,
a round video, a video, an animation, a voice, a file.

Replaces «Тип сообщения» of the trigger ``telegram.message_received`` v2. The kinds after the
photo are read from «Что пришло» (``{{ n1.message.content }}``, TZ-aurora, этап 1).
"""

from typing import ClassVar

from pydantic import Field, field_validator

from allautimize.application.blocks.base import BlockResult, BlockSettings, choice_field
from allautimize.application.blocks.conditions.base import ConditionOutput, PureCondition, yes_no

__all__ = ["MessageContent", "MessageContentSettings", "CONTENT_KINDS"]

#: dict[str, str]: What should be in the message → text for the user.
CONTENT_KINDS = {
    "text": "текст без фото",
    "photo": "фото (с подписью или без)",
    "photo_with_caption": "фото с подписью",
    "video_note": "кружок",
    "video": "видео",
    "animation": "гифка",
    "voice": "голосовое",
    "document": "файл",
}
#: frozenset[str]: Kinds checked by «Что пришло» (``TelegramMessage.content``).
_BY_CONTENT = frozenset({"video_note", "video", "animation", "voice", "document"})
#: list[str]: Kinds checked by the text and the photo (the form shows those fields for them only).
_BY_TEXT = ["text", "photo", "photo_with_caption"]


class MessageContentSettings(BlockSettings):
    """Settings of ``condition.message_content``: the message is given by its text and photo."""

    expected: str = choice_field("Что должно быть в сообщении", CONTENT_KINDS, "photo")
    text: str = Field(
        default="",
        title="Текст или подпись",
        examples=["{{ n1.text }}"],
        json_schema_extra={"x-template": True, "x-show-if": {"expected": _BY_TEXT}},
    )
    photo: str = Field(
        default="",
        title="Фото",
        examples=["{{ n1.photo.file_id }}"],
        json_schema_extra={"x-template": True, "x-show-if": {"expected": _BY_TEXT}},
    )
    # Optional, so the version stays 1: the old kinds do not read it.
    content: str = Field(
        default="",
        title="Что пришло",
        examples=["{{ n1.message.content }}"],
        description="«Что пришло» из триггера или «Ждать сообщение»",
        json_schema_extra={"x-template": True, "x-show-if": {"expected": sorted(_BY_CONTENT)}},
    )

    @field_validator("expected")
    @classmethod
    def _known_kind(cls, value: str) -> str:
        if value not in CONTENT_KINDS:
            raise ValueError("Выберите вариант из списка")
        return value


class MessageContent(PureCondition[MessageContentSettings, ConditionOutput]):
    """Checks what the message has: a text, a photo, a photo with a caption."""

    type: ClassVar[str] = "condition.message_content"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Что в сообщении"
    description: ClassVar[str] = (
        "Проверяет, что пришло: текст, фото, фото с подписью, кружок, видео, гифка, голосовое "
        "или файл."
    )
    Settings = MessageContentSettings
    Output = ConditionOutput

    def decide(self, settings: MessageContentSettings) -> BlockResult[ConditionOutput]:
        """Go by «Да» if the message has what is expected."""
        if settings.expected in _BY_CONTENT:
            return yes_no(settings.content.strip() == settings.expected)
        has_text = bool(settings.text.strip())
        has_photo = bool(settings.photo.strip())
        if settings.expected == "text":
            return yes_no(has_text and not has_photo)
        if settings.expected == "photo_with_caption":
            return yes_no(has_photo and has_text)
        return yes_no(has_photo)
