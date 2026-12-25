"""Data blocks with texts: change, split, find a number/phone/email/link/date in a text."""

import re
from typing import ClassVar

from pydantic import Field, field_validator

from allautimize.application.blocks.base import (
    BlockOutput,
    BlockResult,
    ExecutionContext,
    FatalError,
    choice_field,
    template_field,
)
from allautimize.application.blocks.data.base import DataBlock, DataSettings
from allautimize.application.blocks.data.regex import MAX_PATTERN, SEARCH_TIMEOUT, find_all
from allautimize.application.models.app.crypto import detect_network

__all__ = [
    "TransformText",
    "TransformTextSettings",
    "SplitText",
    "SplitTextSettings",
    "ExtractFromText",
    "ExtractSettings",
    "ExtractFromTextV2",
    "ExtractV2Settings",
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
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"trim", "skip_empty"})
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


# ── «Найти в тексте» v2 (TZ-controls, этап 6): регулярные выражения, все совпадения, группы ──

#: dict[str, str]: What to find in v2 → text for the user.
EXTRACT_KINDS_V2 = {
    "number": "числа",
    "phone": "телефоны",
    "email": "email",
    "url": "ссылки",
    "date": "даты",
    "wallet": "адреса кошельков (TRON, Ethereum, Bitcoin, TON)",
    "regex": "своё регулярное выражение",
}
#: re.Pattern: Words that look like an address; the network is checked by ``detect_network``.
_WALLET = re.compile(
    r"\b(?:T[1-9A-HJ-NP-Za-km-z]{33}|0x[0-9a-fA-F]{40}|bc1[02-9ac-hj-np-z]{11,71}"
    r"|[13][1-9A-HJ-NP-Za-km-z]{25,34})\b|(?<![\w-])[EU]Q[A-Za-z0-9_-]{46}(?![\w-])",
    re.IGNORECASE,
)


class ExtractV2Settings(DataSettings):
    """Settings of ``data.extract`` v2."""

    value: str = template_field("Текст", default="", examples=["{{ n1.message.text }}"])
    kind: str = choice_field("Что найти", EXTRACT_KINDS_V2, "number")
    pattern: str = Field(
        default="",
        max_length=MAX_PATTERN,
        title="Регулярное выражение",
        examples=[r"К2:\s*(?P<k2>[\d.,]+).*?К3:\s*(?P<k3>[\d.,]+)"],
        description="Python re. Имя группы латиницей (?P<amount>…) — поле {{ nX.fields.amount }}",
        json_schema_extra={"x-show-if": {"kind": "regex"}},
    )
    group: str = Field(
        default="",
        max_length=40,
        title="Что брать из совпадения",
        examples=["1", "amount"],
        description="Пусто — всё совпадение; число — номер скобок; имя — именованная группа",
        json_schema_extra={"x-show-if": {"kind": "regex"}},
    )
    ignore_case: bool = Field(
        default=True,
        title="Без учёта регистра",
        json_schema_extra={"x-show-if": {"kind": "regex"}},
    )
    dot_all: bool = Field(
        default=False,
        title="Точка — и перенос строки",
        description="Иначе . не переходит на следующую строку; ^ и $ — начало и конец строки",
        json_schema_extra={"x-show-if": {"kind": "regex"}},
    )

    @field_validator("kind")
    @classmethod
    def _known(cls, value: str) -> str:
        if value not in EXTRACT_KINDS_V2:
            raise ValueError("Выберите вариант из списка")
        return value


class TextMatch(BlockOutput):
    """One match of the expression."""

    value: str = Field(title="Найденное (что брать)")
    groups: list[str] = Field(default_factory=list, title="Скобки по номерам")
    fields: dict[str, str] = Field(default_factory=dict, title="Именованные группы")


class ExtractV2Output(BlockOutput):
    """Output of ``data.extract`` v2."""

    found: bool = Field(title="Найдено")
    value: str = Field(default="", title="Первое найденное")
    all: list[str] = Field(default_factory=list, title="Всё найденное")
    count: int = Field(default=0, title="Сколько найдено")
    fields: dict[str, str] = Field(
        default_factory=dict,
        title="Поля первого совпадения",
        description="Именованные группы: {{ nX.fields.amount }}",
    )
    matches: list[TextMatch] = Field(default_factory=list, title="Все совпадения")


class ExtractFromTextV2(DataBlock[ExtractV2Settings, ExtractV2Output]):
    """Finds all numbers, phones, emails, links, dates, wallets or matches of an expression."""

    type: ClassVar[str] = "data.extract"
    version: ClassVar[int] = 2
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"group", "ignore_case", "dot_all"})
    title: ClassVar[str] = "Найти в тексте"
    description: ClassVar[str] = (
        "Находит в тексте все числа, телефоны, email, ссылки, даты, адреса кошельков или "
        "совпадения своего регулярного выражения; именованные группы — поля."
    )
    # The expression is searched in a child process with its own limit (blocks/data/regex.py).
    timeout: ClassVar[float] = SEARCH_TIMEOUT + 5
    Settings = ExtractV2Settings
    Output = ExtractV2Output

    async def run(
        self, settings: ExtractV2Settings, ctx: ExecutionContext
    ) -> BlockResult[ExtractV2Output]:
        """Find.

        Raises:
            FatalError: No expression, a wrong one, no such group, or the search is too long.
        """
        if settings.kind != "regex":
            values = self._ready(settings.kind, settings.value)
            matches = [TextMatch(value=v) for v in values]
        else:
            matches = await self._expression(settings)
        values = [m.value for m in matches]
        return BlockResult(
            ExtractV2Output(
                found=bool(matches),
                value=values[0] if values else "",
                all=values,
                count=len(values),
                fields=matches[0].fields if matches else {},
                matches=matches,
            )
        )

    @staticmethod
    def _ready(kind: str, text: str) -> list[str]:
        """Matches of a ready pattern («все числа», «все кошельки»…)."""
        if kind == "wallet":
            return [w for w in _WALLET.findall(text) if detect_network(w) is not None]
        found = [m.group(0).strip(" .,;") for m in _PATTERNS[kind].finditer(text)]
        if kind == "phone":
            found = [_phone(f) for f in found]
        elif kind == "number":
            found = [re.sub(r"[\s  ]", "", f) for f in found]
        return [f for f in found if f]

    @staticmethod
    async def _expression(settings: ExtractV2Settings) -> list[TextMatch]:
        """Matches of the user's expression, the part «что брать» of each."""
        if not settings.pattern.strip():
            raise FatalError("Не задано регулярное выражение")
        flags = re.MULTILINE
        if settings.ignore_case:
            flags |= re.IGNORECASE
        if settings.dot_all:
            flags |= re.DOTALL
        group = settings.group.strip()
        found: list[TextMatch] = []
        for raw in await find_all(settings.pattern, settings.value, flags):
            groups, named = raw["groups"], raw["named"]
            if not group:
                value = raw["value"]
            elif group.isdigit():
                number = int(group)
                if number == 0:
                    value = raw["value"]
                elif number > len(groups):
                    raise FatalError(f"В выражении нет скобок номер {number}")
                else:
                    value = groups[number - 1]
            elif group in named:
                value = named[group]
            else:
                raise FatalError(f"В выражении нет группы «{group}»")
            found.append(TextMatch(value=value, groups=groups, fields=named))
        return found
