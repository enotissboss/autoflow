"""Block ``data.find_keywords`` («Найти по ключевым словам»): which reports are among messages.

Each rule is a report (or any kind of message) with sets of keywords: a message is the report
if it has all phrases of at least one set — and, if asked, the date (yesterday, today…).
The block takes a whole list (``{{ n2.messages }}``), so a schema needs no loop: the first
fitting element of the list is taken for each rule (the history is newest first).
"""

from typing import Any, ClassVar

from pydantic import Field, field_validator

from allautimize.application.blocks.base import (
    Block,
    BlockCategory,
    BlockOutput,
    BlockResult,
    BlockSettings,
    ExecutionContext,
    FatalError,
    Port,
    choice_field,
    template_field,
)
from allautimize.application.blocks.data.textmatch import (
    DAY_CHOICES,
    has_date,
    keyword_sets,
    matches_any_set,
    target_day,
)
from allautimize.application.blocks.values import ListValue, as_text, get_path, list_template_field

__all__ = ["FindKeywords", "FindKeywordsSettings", "FindKeywordsOutput", "KeywordRule"]

ALL_PORT = "all"
MISSING_PORT = "missing"
#: int: Rules of one block.
MAX_RULES = 30
#: int: Elements looked through.
MAX_ITEMS = 5000
_DATE_CHOICES = {"none": "Не проверять", **DAY_CHOICES}


class KeywordRule(BlockSettings):
    """A kind of message to find: its name and sets of keywords."""

    name: str = Field(title="Название", min_length=1, max_length=100, examples=["Время сделки ОБМ"])
    keywords: str = Field(
        title="Наборы слов",
        min_length=1,
        max_length=3000,
        description=(
            "Слова набора — через запятую, наборы — через «;». Подходит, если есть все слова "
            "хотя бы одного набора"
        ),
        examples=["время сделки обм, ожидание, касса отправка; обм, всего клиентов"],
    )
    required: bool = Field(default=True, title="Обязательно (нет — в «Чего нет»)")

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        return value.strip()

    @field_validator("keywords")
    @classmethod
    def _sets(cls, value: str) -> str:
        if not keyword_sets(value):
            raise ValueError("Укажите хотя бы одно слово")
        return value


class FindKeywordsSettings(BlockSettings):
    """Settings of ``data.find_keywords``."""

    items: ListValue = list_template_field(
        "Где искать (список)",
        examples=["{{ n2.messages }}"],
        description="Сообщения из «Сообщения чата за период» или любой другой список",
    )
    field: str = Field(
        default="text",
        max_length=200,
        title="Поле с текстом",
        description="У сообщений — text; пусто — сам элемент списка",
    )
    rules: list[KeywordRule] = Field(min_length=1, max_length=MAX_RULES, title="Что искать")
    date: str = choice_field("В тексте должна быть дата", _DATE_CHOICES, "none")
    custom_date: str = template_field(
        "Дата (для «Указанная дата»)", default="", examples=["2026-10-25"]
    )
    utc_offset: int = Field(default=3, ge=-12, le=14, title="Часовой пояс, UTC+ (Москва — 3)")

    @field_validator("date")
    @classmethod
    def _known(cls, value: str) -> str:
        if value not in _DATE_CHOICES:
            raise ValueError("Выберите вариант из списка")
        return value


class FoundItem(BlockOutput):
    """A rule and the element that fits it."""

    name: str = Field(title="Что найдено")
    message_id: int = Field(default=0, title="ID сообщения")
    text: str = Field(default="", title="Текст")
    item: Any = Field(default=None, title="Элемент целиком")


class FindKeywordsOutput(BlockOutput):
    """Output of ``data.find_keywords``."""

    all_found: bool = Field(title="Всё обязательное найдено")
    found: list[FoundItem] = Field(default_factory=list, title="Найдено")
    found_names: list[str] = Field(default_factory=list, title="Что найдено (названия)")
    missing: list[str] = Field(default_factory=list, title="Чего нет (обязательное)")
    missing_text: str = Field(default="", title="Чего нет — текстом через запятую")
    message_ids: list[int] = Field(default_factory=list, title="ID найденных сообщений")
    date: str = Field(default="", title="Проверенная дата (ДД.ММ.ГГГГ)")
    checked: int = Field(default=0, title="Сколько элементов просмотрено")


class FindKeywords(Block[FindKeywordsSettings, FindKeywordsOutput]):
    """Finds kinds of messages (reports) in a list by sets of keywords and, if asked, a date."""

    type: ClassVar[str] = "data.find_keywords"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"utc_offset"})
    category: ClassVar[BlockCategory] = BlockCategory.TRANSFORM
    title: ClassVar[str] = "Найти по ключевым словам"
    description: ClassVar[str] = (
        "Ищет в списке сообщения по наборам ключевых слов (без учёта регистра, ё/е и тире) и, "
        "если нужно, с датой: какие отчёты пришли и каких нет."
    )
    ports: ClassVar[tuple[Port, ...]] = (
        Port(ALL_PORT, "Всё найдено"),
        Port(MISSING_PORT, "Чего-то нет"),
    )
    timeout: ClassVar[float] = 10.0
    Settings = FindKeywordsSettings
    Output = FindKeywordsOutput
    history_fields: ClassVar[frozenset[str]] = frozenset(
        {
            "date",
            "found[].message_id",
            "found[].name",
            "found_names",
            "message_ids",
            "missing",
            "missing_text",
        }
    )

    async def run(
        self, settings: FindKeywordsSettings, ctx: ExecutionContext
    ) -> BlockResult[FindKeywordsOutput]:
        """Go through the list once per rule.

        Raises:
            FatalError: A wrong date, or two rules with the same name.
        """
        names = [r.name for r in settings.rules]
        if len(set(names)) != len(names):
            raise FatalError("У двух правил одинаковое название")
        day = None
        if settings.date != "none":
            day = target_day(settings.date, settings.custom_date, settings.utc_offset)
        texts = [(item, self._text(item, settings.field)) for item in settings.items[:MAX_ITEMS]]
        found: list[FoundItem] = []
        for rule in settings.rules:
            sets = keyword_sets(rule.keywords)
            for item, text in texts:
                if matches_any_set(text, sets) and (day is None or has_date(text, day)):
                    message_id = item.get("message_id") if isinstance(item, dict) else None
                    found.append(
                        FoundItem(
                            name=rule.name,
                            message_id=message_id if isinstance(message_id, int) else 0,
                            text=text[:4000],
                            item=item,
                        )
                    )
                    break
        found_names = [f.name for f in found]
        missing = [r.name for r in settings.rules if r.required and r.name not in found_names]
        output = FindKeywordsOutput(
            all_found=not missing,
            found=found,
            found_names=found_names,
            missing=missing,
            missing_text=", ".join(missing),
            message_ids=[f.message_id for f in found if f.message_id],
            date=day.strftime("%d.%m.%Y") if day else "",
            checked=len(texts),
        )
        return BlockResult(output, ALL_PORT if not missing else MISSING_PORT)

    @staticmethod
    def _text(item: Any, field: str) -> str:
        """Text of an element: its field, or the element itself."""
        if not field.strip() or not isinstance(item, dict):
            return as_text(item)
        try:
            return as_text(get_path(item, field.strip()))
        except FatalError:
            return ""  # an element without the field (a photo without a caption)
