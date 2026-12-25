"""System check for the administrator: is everything really working after an update."""

import asyncio
from dataclasses import dataclass, field

from allautimize.application.repositories.postgresql.automations import AutomationRepository
from allautimize.application.repositories.postgresql.executions import ExecutionRepository
from allautimize.application.repositories.rabbitmq.topology import RUNS_QUEUE
from allautimize.application.repositories.system.health import HealthRepository

__all__ = ["SystemCheckService", "CheckItem", "STUCK_AFTER_S"]

#: int: A run queued or running longer than this is stuck, seconds.
STUCK_AFTER_S = 10 * 60
#: int: How many broken triggers to name.
_TRIGGERS_SHOWN = 10


@dataclass(frozen=True)
class CheckItem:
    """One check: a key, a title and a text for the administrator.

    Attributes:
        key: Stable id of the check.
        title: Name on the site.
        ok: Everything is fine.
        message: Short result.
        details: Lines with the details (which triggers, etc.).
    """

    key: str
    title: str
    ok: bool
    message: str
    details: list[str] = field(default_factory=list)


class SystemCheckService:
    """Connections, executor, triggers and runs — all checks at once."""

    def __init__(
        self,
        health: HealthRepository,
        executions: ExecutionRepository,
        automations: AutomationRepository,
    ) -> None:
        """Init.

        Args:
            health: Availability checks of the connections.
            executions: Runs repository.
            automations: Automations repository.
        """
        self._health = health
        self._executions = executions
        self._automations = automations

    async def run(self) -> list[CheckItem]:
        """Run every check. A database failure is reported as a check, not raised."""
        postgres, redis, rabbitmq, consumers = await asyncio.gather(
            self._health.check_postgres(),
            self._health.check_redis(),
            self._health.check_rabbitmq(),
            self._health.runs_consumers(RUNS_QUEUE.name),
        )
        items = [
            _available("postgres", "База данных (PostgreSQL)", postgres),
            _available("redis", "Redis", redis),
            _available("rabbitmq", "Очередь (RabbitMQ)", rabbitmq),
            _executor(consumers),
        ]
        if not postgres:
            return items
        failed, stuck = await self._executions.health_counts(STUCK_AFTER_S)
        broken = await self._automations.list_trigger_errors(_TRIGGERS_SHOWN)
        items += [
            CheckItem(
                "triggers",
                "Триггеры включённых автоматизаций",
                not broken,
                "все работают" if not broken else f"с ошибкой: {len(broken)}",
                [f"«{name}»: {error}" for name, error in broken],
            ),
            CheckItem(
                "stuck_runs",
                "Зависшие запуски",
                stuck == 0,
                "нет" if stuck == 0 else f"{stuck} в очереди или в работе дольше 10 минут",
            ),
            CheckItem(
                "failed_runs",
                "Упавшие запуски за сутки",
                True,  # ошибки пользователей (неверная таблица, токен) — не поломка сервиса
                "нет" if failed == 0 else f"{failed} — посмотрите в «Запусках»",
            ),
        ]
        return items


def _available(key: str, title: str, ok: bool) -> CheckItem:
    return CheckItem(key, title, ok, "доступна" if ok else "недоступна")


def _executor(consumers: int | None) -> CheckItem:
    if consumers is None:
        return CheckItem(
            "executor", "Исполнитель (executor)", False, "не удалось узнать: очередь недоступна"
        )
    if consumers == 0:
        return CheckItem(
            "executor", "Исполнитель (executor)", False, "не запущен: запуски не выполняются"
        )
    return CheckItem(
        "executor", "Исполнитель (executor)", True, f"работает (экземпляров: {consumers})"
    )
