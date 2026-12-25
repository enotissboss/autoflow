"""Condition ``condition.message_content`` («Что в сообщении»): text, photo, photo with a caption.

Replaces «Тип сообщения» of the trigger ``telegram.message_received`` v2.
"""

from typing import ClassVar

from pydantic import field_validator

from allautimize.application.blocks.base import (
    BlockResult,
    BlockSettings,
    choice_field,
    template_field,
)
from allautimize.application.blocks.conditions.base import ConditionOutput, PureCondition, yes_no

__all__ = ["MessageContent", "MessageContentSettings", "CONTENT_KINDS"]

#: dict[str, str]: What should be in the message → text for the user.
CONTENT_KINDS = {
    "text": "текст без фото",
    "photo": "фото (с подписью или без)",
    "photo_with_caption": "фото с подписью",
}


class MessageContentSettings(BlockSettings):
    """Settings of ``condition.message_content``: the message is given by its text and photo."""

    expected: str = choice_field("Что должно быть в сообщении", CONTENT_KINDS, "photo")
    text: str = template_field("Текст или подпись", default="", examples=["{{ n1.text }}"])
    photo: str = template_field("Фото", default="", examples=["{{ n1.photo.file_id }}"])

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
    description: ClassVar[str] = "Проверяет, что пришло: текст, фото или фото с подписью."
    Settings = MessageContentSettings
    Output = ConditionOutput

    def decide(self, settings: MessageContentSettings) -> BlockResult[ConditionOutput]:
        """Go by «Да» if the message has what is expected."""
        has_text = bool(settings.text.strip())
        has_photo = bool(settings.photo.strip())
        if settings.expected == "text":
            return yes_no(has_text and not has_photo)
        if settings.expected == "photo_with_caption":
            return yes_no(has_photo and has_text)
        return yes_no(has_photo)
