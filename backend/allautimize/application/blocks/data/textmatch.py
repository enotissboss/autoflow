"""Text of reports: one form for comparison, the ways a date is written, sets of keywords.

Shared by «Найти по ключевым словам» and «Дата в тексте». Pure functions: no I/O.
"""

import re
from datetime import date, datetime, timedelta, timezone

from allautimize.application.blocks.base import FatalError

__all__ = [
    "normalize",
    "date_variants",
    "has_date",
    "target_day",
    "keyword_sets",
    "matches_any_set",
    "DAY_CHOICES",
]

#: dict[str, str]: Which date a text must have → title in the form.
DAY_CHOICES = {
    "yesterday": "Вчера",
    "today": "Сегодня",
    "custom": "Указанная дата",
}

_MONTHS_GENITIVE = (
    "января", "февраля", "марта", "апреля", "мая", "июня",
    "июля", "августа", "сентября", "октября", "ноября", "декабря",
)  # fmt: skip
_MONTHS_NOMINATIVE = (
    "январь", "февраль", "март", "апрель", "май", "июнь",
    "июль", "август", "сентябрь", "октябрь", "ноябрь", "декабрь",
)  # fmt: skip


def normalize(text: str) -> str:
    """One form of a text for comparison: lower case, ё → е, dashes and slashes → spaces.

    «Время сделки — ОБМ», «время сделки обм» and «Время-сделки/ОБМ» become the same.
    """
    value = (text or "").lower().replace("ё", "е")
    value = re.sub(r"[\\/—–‒-]", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def date_variants(day: date) -> set[str]:
    """Ways a date is written in reports: 25.10.26, 25.10.2026, 25.10, «25 октября»."""
    out = {day.strftime("%d.%m.%y"), day.strftime("%d.%m.%Y"), day.strftime("%d.%m")}
    for name in (_MONTHS_GENITIVE[day.month - 1], _MONTHS_NOMINATIVE[day.month - 1]):
        out.add(f"{day.day} {name}")
        out.add(f"{day.day:02d} {name}")
    return out


def has_date(text: str, day: date) -> bool:
    """The text has the date in one of its ways (after :func:`normalize`)."""
    norm = normalize(text)
    for variant in date_variants(day):
        # Not part of a longer number: «5.10» must not match inside «15.10» or «25.10.2026».
        if re.search(rf"(?<![\d.]){re.escape(variant)}(?![\d])", norm):
            return True
    return False


def target_day(which: str, custom: str, utc_offset: int, now: datetime | None = None) -> date:
    """The date to look for: yesterday or today in the time zone, or a typed date.

    Args:
        which: ``yesterday``, ``today`` or ``custom``.
        custom: The date for ``custom``: ``2026-10-25`` or ``25.10.2026``.
        utc_offset: Hours of the time zone, e.g. 3 for Moscow.
        now: Current moment (tests).

    Raises:
        FatalError: An unknown choice, or the typed date is not a date.
    """
    moment = (now or datetime.now(timezone.utc)).astimezone(timezone(timedelta(hours=utc_offset)))
    if which == "today":
        return moment.date()
    if which == "yesterday":
        return moment.date() - timedelta(days=1)
    if which != "custom":
        raise FatalError("Выберите, какую дату искать")
    value = str(custom).strip()
    for pattern in ("%Y-%m-%d", "%d.%m.%Y", "%d.%m.%y"):
        try:
            return datetime.strptime(value[:10], pattern).date()
        except ValueError:
            continue
    raise FatalError(f"«{value[:40]}» — не дата: ожидается 2026-10-25 или 25.10.2026")


def keyword_sets(text: str) -> list[tuple[str, ...]]:
    """Sets of keywords: sets separated by «;» or new lines, phrases of a set by commas.

    ``"кб время сделки, в очереди, в кассе; время сделки, этаж"`` → two sets.
    """
    out = []
    for line in re.split(r"[;\n]+", str(text or "")):
        words = tuple(normalize(w) for w in line.split(",") if normalize(w))
        if words:
            out.append(words)
    return out


def matches_any_set(text: str, sets: list[tuple[str, ...]]) -> bool:
    """All phrases of at least one set are in the text (the text is normalized here)."""
    norm = normalize(text)
    return any(all(word in norm for word in words) for words in sets)
