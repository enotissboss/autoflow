"""Data blocks with texts: change, split, find a number/phone/email/link/date in a text."""

import re
from typing import ClassVar

from pydantic import Field, field_validator

from allautimize.application.blocks.base import (
    BlockOutput,
    BlockResult,
    ExecutionContext,
    choice_field,
    template_field,
)
from allautimize.application.blocks.data.base import DataBlock, DataSettings

__all__ = [
    "TransformText",
    "TransformTextSettings",
    "SplitText",
    "SplitTextSettings",
    "ExtractFromText",
    "ExtractSettings",
    "TEXT_ACTIONS",
    "EXTRACT_KINDS",
    "MAX_PARTS",
]

#: dict[str, str]: Action → text for the user.
TEXT_ACTIONS = {
    "replace": "заменить",
    "trim": "убрать пробелы по краям",
    "upper": "ВЕРХНИЙ регистр",
    "lower": "нижний регистр",
    "capitalize": "С заглавной буквы",
    "first_n": "первые N символов",
}


class TransformTextSettings(DataSettings):
    """Settings of ``data.text_transform``."""

    value: str = template_field("Текст", default="", examples=["{{ n1.text }}"])
    action: str = choice_field("Что сделать", TEXT_ACTIONS, "replace")
    find: str = template_field("Что заменить", default="")
    replace_with: str = template_field("На что", default="")
    length: int = Field(default=100, ge=0, le=4096, title="Сколько символов (для «первые N»)")

    @field_validator("action")
    @classmethod
    def _known(cls, value: str) -> str:
        if value not in TEXT_ACTIONS:
            raise ValueError("Выберите действие из списка")
        return value


class TextOutput(BlockOutput):
    """Output of ``data.text_transform``."""

    text: str = Field(title="Текст")


class TransformText(DataBlock[TransformTextSettings, TextOutput]):
    """One action with a text: replace, trim, case, first N characters."""

    type: ClassVar[str] = "data.text_transform"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Изменить текст"
    description: ClassVar[str] = (
        "Одно действие с текстом: заменить, убрать пробелы, регистр, обрезать."
    )
    Settings = TransformTextSettings
    Output = TextOutput

    async def run(
        self, settings: TransformTextSettings, ctx: ExecutionContext
    ) -> BlockResult[TextOutput]:
        """Change the text."""
        value, action = settings.value, settings.action
        if action == "replace":
            text = value.replace(settings.find, settings.replace_with) if settings.find else value
        elif action == "trim":
            text = value.strip()
        elif action == "upper":
            text = value.upper()
        elif action == "lower":
            text = value.lower()
        elif action == "capitalize":
            text = value[:1].upper() + value[1:]
        else:
            text = value[: settings.length]
        return BlockResult(TextOutput(text=text))


#: int: Parts of a split text available as «Часть 1» … «Часть N».
MAX_PARTS = 10


class SplitTextSettings(DataSettings):
    """Settings of ``data.split_text``."""

    value: str = template_field("Текст", default="", examples=["{{ n1.text }}"])
    separator: str = Field(default=",", title="Разделитель", description="Пусто — по строкам")
    trim: bool = Field(default=True, title="Убрать пробелы у частей")
    skip_empty: bool = Field(default=True, title="Пропускать пустые части")


class SplitTextOutput(BlockOutput):
    """Output of ``data.split_text``: the parts and the first ten of them as fields."""

    parts: list[str] = Field(default_factory=list, title="Все части")
    count: int = Field(default=0, title="Сколько частей")
    part_1: str = Field(default="", title="Часть 1")
    part_2: str = Field(default="", title="Часть 2")
    part_3: str = Field(default="", title="Часть 3")
    part_4: str = Field(default="", title="Часть 4")
    part_5: str = Field(default="", title="Часть 5")
    part_6: str = Field(default="", title="Часть 6")
    part_7: str = Field(default="", title="Часть 7")
    part_8: str = Field(default="", title="Часть 8")
    part_9: str = Field(default="", title="Часть 9")
    part_10: str = Field(default="", title="Часть 10")


class SplitText(DataBlock[SplitTextSettings, SplitTextOutput]):
    """Splits a text by a separator into parts."""

    type: ClassVar[str] = "data.split_text"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Разделить текст"
    description: ClassVar[str] = (
        "Разбивает текст по разделителю: части доступны как «Часть 1», «Часть 2»…"
    )
    Settings = SplitTextSettings
    Output = SplitTextOutput

    async def run(
        self, settings: SplitTextSettings, ctx: ExecutionContext
    ) -> BlockResult[SplitTextOutput]:
        """Split."""
        raw = (
            settings.value.splitlines()
            if settings.separator == ""
            else settings.value.split(settings.separator)
        )
        parts = [p.strip() if settings.trim else p for p in raw]
        if settings.skip_empty:
            parts = [p for p in parts if p.strip()]
        named = {f"part_{i + 1}": part for i, part in enumerate(parts[:MAX_PARTS])}
        return BlockResult(SplitTextOutput(parts=parts, count=len(parts), **named))


#: dict[str, str]: What to find → text for the user.
EXTRACT_KINDS = {
    "number": "число",
    "phone": "телефон",
    "email": "email",
    "url": "ссылку",
    "date": "дату",
}
_PATTERNS = {
    "number": re.compile(r"-?\d[\d   ]*(?:[.,]\d+)?"),
    "phone": re.compile(r"(?:\+?\d[\s\-()]*){10,15}"),
    "email": re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),
    "url": re.compile(
        r"(?:https?://|www\.)[^\s<>\"']+|\b[\w-]+\.(?:ru|com|рф|org|net|io)(?:/[^\s]*)?"
    ),
    "date": re.compile(r"\b\d{1,2}[./-]\d{1,2}[./-]\d{2,4}\b|\b\d{4}-\d{2}-\d{2}\b"),
}


class ExtractSettings(DataSettings):
    """Settings of ``data.extract``."""

    value: str = template_field("Текст", default="", examples=["{{ n1.text }}"])
    kind: str = choice_field("Что найти", EXTRACT_KINDS, "number")

    @field_validator("kind")
    @classmethod
    def _known(cls, value: str) -> str:
        if value not in EXTRACT_KINDS:
            raise ValueError("Выберите вариант из списка")
        return value


class ExtractOutput(BlockOutput):
    """Output of ``data.extract``."""

    found: bool = Field(title="Найдено")
    value: str = Field(default="", title="Первое найденное")
    all: list[str] = Field(default_factory=list, title="Всё найденное")


class ExtractFromText(DataBlock[ExtractSettings, ExtractOutput]):
    """Finds the first number, phone, email, link or date in a text (no regular expressions)."""

    type: ClassVar[str] = "data.extract"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Найти в тексте"
    description: ClassVar[str] = "Находит в тексте первое число, телефон, email, ссылку или дату."
    Settings = ExtractSettings
    Output = ExtractOutput

    async def run(
        self, settings: ExtractSettings, ctx: ExecutionContext
    ) -> BlockResult[ExtractOutput]:
        """Find."""
        found = [
            m.group(0).strip(" .,;") for m in _PATTERNS[settings.kind].finditer(settings.value)
        ]
        if settings.kind == "phone":
            found = [_phone(f) for f in found]
        elif settings.kind == "number":
            found = [re.sub(r"[\s  ]", "", f) for f in found]
        found = [f for f in found if f]
        return BlockResult(
            ExtractOutput(found=bool(found), value=found[0] if found else "", all=found)
        )


def _phone(raw: str) -> str:
    """«8 (900) 123-45-67» → «+79001234567»."""
    digits = re.sub(r"\D", "", raw)
    if len(digits) == 11 and digits[0] == "8":
        digits = "7" + digits[1:]
    return "+" + digits
