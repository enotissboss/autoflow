"""Сводка пространства для дашборда на главной (ТЗ «удобство», этап 6)."""

from datetime import date
from typing import Literal
from uuid import UUID

from allautimize.core.models.base import BaseModel

__all__ = ["DayRuns", "Attention", "Dashboard"]


class DayRuns(BaseModel):
    """Запуски от триггеров за один день (UTC), тестовые не считаются."""

    day: date
    success: int
    failed: int


class Attention(BaseModel):
    """Автоматизация, которой нужно внимание человека.

    Attributes:
        reason: ``trigger_error`` — триггер не работает; ``failed_runs`` — ошибки запусков за сутки;
            ``unpublished`` — у включённой есть неопубликованные правки.
    """

    automation_id: UUID
    name: str
    reason: Literal["trigger_error", "failed_runs", "unpublished"]
    detail: str


class Dashboard(BaseModel):
    """Сводка за последние дни."""

    days: list[DayRuns]
    runs_total: int
    runs_failed: int
    ai_requests: int
    #: float: Стоимость запросов к ИИ, $.
    ai_cost: float
    automations_total: int
    automations_active: int
    attention: list[Attention]
