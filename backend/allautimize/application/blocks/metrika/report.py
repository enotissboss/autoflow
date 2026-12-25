"""Yandex Metrica block: a report — visits, users, sources for a period (TZ-aurora, этап 10).

One request of the Reporting API per counter: the sum and the breakdown by counter, as the
reports of the sources of several sites («120 (30+60+20+10)»).
"""

import re
from datetime import date, datetime, timedelta
from typing import Any, ClassVar
from uuid import UUID
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator, model_validator

from allautimize.application.blocks.base import (
    BlockOutput,
    BlockResult,
    BlockSettings,
    FatalError,
    HttpClient,
    choice_field,
    credential_field,
    template_field,
)
from allautimize.application.blocks.credential_kinds import METRIKA_CREDENTIAL
from allautimize.application.blocks.data.base import format_number
from allautimize.application.blocks.data.dates import parse_datetime
from allautimize.application.blocks.http.service import ServiceBlock
from allautimize.application.blocks.metrika.api import stat

__all__ = ["MetrikaReport", "MetrikaReportSettings", "MetrikaReportOutput", "MAX_COUNTERS"]

#: dict[str, str]: Period → title in the form.
_PERIODS = {
    "today": "Сегодня",
    "yesterday": "Вчера",
    "month": "С 1-го числа по сегодня",
    "last_7": "Последние 7 дней",
    "range": "С даты по дату",
}
#: int: Most counters in one report.
MAX_COUNTERS = 20
#: str: Time zone of the dates of the periods.
_ZONE = "Europe/Moscow"
_SEPARATORS = re.compile(r"[\s,;]+")
_NAME = re.compile(r"^ym:[a-z]{1,3}:[A-Za-z0-9]+$")


def _names(value: str, title: str) -> str:
    """Comma-separated names of the API («ym:s:visits»), checked.

    Raises:
        ValueError: A name is not of the API.
    """
    names = [n for n in _SEPARATORS.split(value.strip()) if n]
    wrong = [n for n in names if not _NAME.match(n)]
    if wrong:
        raise ValueError(f"{title}: «{wrong[0][:40]}» — нужно имя Метрики, например ym:s:visits")
    return ",".join(names)


def _short(name: str) -> str:
    """Key of a metric or a grouping in the output: «ym:s:visits» → «visits»."""
    return name.rsplit(":", 1)[-1]


class MetrikaReportSettings(BlockSettings):
    """Settings of ``metrika.report``."""

    credential_id: UUID = credential_field("Яндекс.Метрика")
    counters: str = template_field(
        "Счётчики (ID через запятую, пусто — из подключения)",
        default="",
        examples=["12345678, 87654321"],
    )
    metrics: str = Field(
        default="ym:s:visits",
        min_length=1,
        title="Что считать (метрики через запятую)",
        examples=["ym:s:visits", "ym:s:visits,ym:s:users"],
    )
    dimensions: str = Field(
        default="",
        title="Разбить по (группировки, необязательно)",
        examples=["ym:s:lastTrafficSource", "ym:s:referer"],
    )
    filters: str = template_field(
        "Фильтр (необязательно)",
        default="",
        examples=["ym:s:lastTrafficSource=='direct'", "ym:s:refererDomain=@'bestchange'"],
    )
    period: str = choice_field("За какой период", _PERIODS, "yesterday")
    date_from: str = Field(
        default="",
        title="С (дата)",
        examples=["01.10.2026", "{{ n1.date }}"],
        json_schema_extra={"x-template": True, "x-show-if": {"period": "range"}},
    )
    date_to: str = Field(
        default="",
        title="По (дата, пусто — сегодня)",
        json_schema_extra={"x-template": True, "x-show-if": {"period": "range"}},
    )
    limit: int = Field(default=100, ge=1, le=10_000, title="Не больше строк")

    @field_validator("metrics")
    @classmethod
    def _metrics(cls, value: str) -> str:
        names = _names(value, "Метрики")
        if not names:
            raise ValueError("Укажите, что считать, например ym:s:visits")
        return names

    @field_validator("dimensions")
    @classmethod
    def _dimensions(cls, value: str) -> str:
        return _names(value, "Группировки")

    @field_validator("period")
    @classmethod
    def _known(cls, value: str) -> str:
        if value not in _PERIODS:
            raise ValueError("Выберите период из списка")
        return value

    @model_validator(mode="after")
    def _range(self) -> "MetrikaReportSettings":
        if self.period == "range" and not self.date_from.strip():
            raise ValueError("Укажите, с какой даты")
        return self


class MetrikaReportOutput(BlockOutput):
    """Output of ``metrika.report``."""

    totals: dict[str, float] = Field(
        default_factory=dict,
        title="Итоги по метрикам",
        description="Сумма по всем счётчикам: {{ nX.totals.visits }}",
    )
    total: float = Field(default=0, title="Итог первой метрики")
    summary: str = Field(
        default="", title="Итог с разбивкой", description="«120 (30+60+20+10)» — по счётчикам"
    )
    by_counter: list[dict[str, Any]] = Field(
        default_factory=list, title="По счётчикам", description="counter и итоги каждого"
    )
    rows: list[dict[str, Any]] = Field(
        default_factory=list,
        title="Строки",
        description="Группировки и метрики: {{ nX.rows.0.lastTrafficSource }}, …visits",
    )
    date_from: str = Field(default="", title="С даты")
    date_to: str = Field(default="", title="По дату")


class MetrikaReport(ServiceBlock[MetrikaReportSettings, MetrikaReportOutput]):
    """Counts visits, users, sources of counters for a period."""

    type: ClassVar[str] = "metrika.report"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"filters", "limit"})
    title: ClassVar[str] = "Яндекс.Метрика: отчёт"
    description: ClassVar[str] = (
        "Считает визиты, посетителей, источники за период — по одному или нескольким "
        "счётчикам, с суммой и разбивкой."
    )
    credential_type: ClassVar[str | None] = METRIKA_CREDENTIAL
    timeout: ClassVar[float] = 90.0
    Settings = MetrikaReportSettings
    Output = MetrikaReportOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"total", "date_from", "date_to"})

    async def call(
        self, http: HttpClient, data: dict[str, Any], settings: MetrikaReportSettings
    ) -> BlockResult[MetrikaReportOutput]:
        """``GET /stat/v1/data`` for each counter; the totals are summed.

        Raises:
            FatalError: A wrong counter, date, metric, or no access.
            RetryableError: Metrica is unavailable.
        """
        counters = _counters(settings.counters, data)
        start, end = _period(settings)
        params = [
            ("metrics", settings.metrics),
            ("date1", start.isoformat()),
            ("date2", end.isoformat()),
            ("limit", str(settings.limit)),
            ("accuracy", "full"),
        ]
        if settings.dimensions:
            params.append(("dimensions", settings.dimensions))
        if settings.filters.strip():
            params.append(("filters", settings.filters.strip()))
        metrics = [_short(m) for m in settings.metrics.split(",")]
        dimensions = [_short(d) for d in settings.dimensions.split(",") if d]
        totals = dict.fromkeys(metrics, 0.0)
        by_counter: list[dict[str, Any]] = []
        rows: list[dict[str, Any]] = []
        for counter in counters:
            answer = await stat(http, data, counter, params) or {}
            own = dict(
                zip(metrics, (float(v or 0) for v in answer.get("totals") or []), strict=False)
            )
            for name, value in own.items():
                totals[name] += value
            by_counter.append({"counter": counter, **own})
            rows.extend(_rows(answer, counter, dimensions, metrics))
        first = metrics[0]
        output = MetrikaReportOutput(
            totals=totals,
            total=totals[first],
            summary=_summary(totals[first], [c.get(first, 0.0) for c in by_counter]),
            by_counter=by_counter,
            rows=rows,
            date_from=start.isoformat(),
            date_to=end.isoformat(),
        )
        return BlockResult(output)


def _counters(value: str, data: dict[str, Any]) -> list[int]:
    """Counters of the settings, or the counter of the credential.

    Raises:
        FatalError: Not a number, or too many.
    """
    found = [c for c in _SEPARATORS.split(value.strip()) if c] or [str(data.get("counter_id", ""))]
    if not all(c.isdigit() for c in found):
        raise FatalError("Счётчики — номера через запятую, например 12345678, 87654321")
    if len(found) > MAX_COUNTERS:
        raise FatalError(f"Не больше {MAX_COUNTERS} счётчиков в одном отчёте")
    return list(dict.fromkeys(int(c) for c in found))


def _period(settings: MetrikaReportSettings) -> tuple[date, date]:
    """First and last day of the period (Moscow).

    Raises:
        FatalError: A wrong date, or the start is after the end.
    """
    zone = ZoneInfo(_ZONE)
    today = datetime.now(zone).date()
    if settings.period == "today":
        return today, today
    if settings.period == "yesterday":
        return today - timedelta(days=1), today - timedelta(days=1)
    if settings.period == "month":
        return today.replace(day=1), today
    if settings.period == "last_7":
        return today - timedelta(days=6), today
    start = parse_datetime(str(settings.date_from), zone).date()
    end = parse_datetime(str(settings.date_to), zone).date() if settings.date_to else today
    if start > end:
        raise FatalError("Дата «С» позже даты «По»")
    return start, end


def _rows(
    answer: dict[str, Any], counter: int, dimensions: list[str], metrics: list[str]
) -> list[dict[str, Any]]:
    """Rows of a table: the counter, each grouping (its name) and each metric."""
    rows = []
    for line in answer.get("data") or []:
        row: dict[str, Any] = {"counter": counter}
        for name, value in zip(dimensions, line.get("dimensions") or [], strict=False):
            row[name] = (value or {}).get("name") if isinstance(value, dict) else value
        for name, value in zip(metrics, line.get("metrics") or [], strict=False):
            row[name] = float(value or 0)
        rows.append(row)
    return rows


def _summary(total: float, parts: list[float]) -> str:
    """«120 (30+60+20+10)»; one counter — just «120»."""
    text = format_number(total)
    if len(parts) < 2:
        return text
    return f"{text} ({'+'.join(format_number(p) for p in parts)})"
