"""Сводка пространства для дашборда: запуски, расходы ИИ, что требует внимания."""

from datetime import UTC, datetime, timedelta
from uuid import UUID

from allautimize.application.models.db.dashboard import Attention, Dashboard, DayRuns
from allautimize.application.repositories.postgresql.base_repository import BaseRepository
from allautimize.application.repositories.postgresql.handlers.handle_exception import (
    handle_exception,
)

__all__ = ["DashboardRepository"]

#: str: Автоматизации пространства — как в списке: личные человека или группы (он в ней).
#: ``$1`` — человек (``NULL`` — режим администратора), ``$2`` — группа (``NULL`` — личное).
_SPACE = """
    a.deleted_at IS NULL
    AND (CASE WHEN $2::uuid IS NULL
              THEN $1::uuid IS NULL OR (a.group_id IS NULL AND a.owner_id = $1)
              ELSE a.group_id = $2 AND ($1::uuid IS NULL
                   OR a.group_id IN (SELECT m.group_id FROM group_members m WHERE m.user_id = $1))
         END)
"""

#: int: Сколько автоматизаций показать в «Требуют внимания».
_ATTENTION_LIMIT = 8


class DashboardRepository(BaseRepository):
    """Сводка за последние дни для главной страницы."""

    @handle_exception
    async def summary(
        self, owner_id: UUID | None, group_id: UUID | None, days: int = 7
    ) -> Dashboard:
        """Запуски по дням, расходы ИИ, счётчики и «требуют внимания» за ``days`` дней."""
        today = datetime.now(UTC).date()
        since = datetime.combine(today - timedelta(days=days - 1), datetime.min.time(), UTC)
        async with self.session_factory() as conn:
            runs = await conn.fetch(
                f"""
                SELECT (e.started_at AT TIME ZONE 'UTC')::date AS day,
                       count(*) FILTER (WHERE e.status = 'success')::integer AS success,
                       count(*) FILTER (WHERE e.status = 'failed')::integer AS failed
                FROM executions e
                JOIN automations a ON a.id = e.automation_id
                WHERE NOT e.is_test AND e.started_at >= $3 AND {_SPACE}
                GROUP BY 1
                """,
                owner_id,
                group_id,
                since,
            )
            ai = await conn.fetchrow(
                f"""
                SELECT count(*)::integer AS requests, coalesce(sum(u.cost), 0)::float8 AS cost
                FROM ai_usage u
                JOIN automations a ON a.id = u.automation_id
                WHERE u.created_at >= $3 AND {_SPACE}
                """,
                owner_id,
                group_id,
                since,
            )
            counts = await conn.fetchrow(
                f"""
                SELECT count(*)::integer AS total,
                       count(*) FILTER (WHERE a.status = 'active')::integer AS active
                FROM automations a WHERE {_SPACE}
                """,
                owner_id,
                group_id,
            )
            attention = await conn.fetch(
                f"""
                SELECT a.id, a.name, a.status, a.trigger_error, a.latest_version,
                       a.published_revision, a.draft_revision,
                       (SELECT count(*) FROM executions e
                        WHERE e.automation_id = a.id AND NOT e.is_test AND e.status = 'failed'
                          AND e.started_at >= now() - interval '1 day')::integer AS failed_day
                FROM automations a
                WHERE {_SPACE}
                ORDER BY a.updated_at DESC
                """,
                owner_id,
                group_id,
            )
        by_day = {row["day"]: row for row in runs}
        series = [
            DayRuns(
                day=day,
                success=by_day[day]["success"] if day in by_day else 0,
                failed=by_day[day]["failed"] if day in by_day else 0,
            )
            for day in (today - timedelta(days=days - 1 - i) for i in range(days))
        ]
        return Dashboard(
            days=series,
            runs_total=sum(d.success + d.failed for d in series),
            runs_failed=sum(d.failed for d in series),
            ai_requests=ai["requests"],
            ai_cost=ai["cost"],
            automations_total=counts["total"],
            automations_active=counts["active"],
            attention=_attention(attention),
        )


def _attention(rows: list) -> list[Attention]:  # type: ignore[type-arg]
    """Одна причина на автоматизацию, самая важная: триггер, ошибки, неопубликованное."""
    found: list[tuple[int, Attention]] = []
    for row in rows:
        active = row["status"] == "active"
        unpublished = row["latest_version"] is not None and (
            row["published_revision"] != row["draft_revision"]
        )
        if active and row["trigger_error"]:
            item = (0, "trigger_error", f"Триггер не работает: {row['trigger_error']}")
        elif row["failed_day"]:
            item = (1, "failed_runs", f"Ошибок запусков за сутки: {row['failed_day']}")
        elif active and unpublished:
            item = (2, "unpublished", "Есть правки, которые ещё не опубликованы")
        else:
            continue
        found.append(
            (
                item[0],
                Attention(
                    automation_id=row["id"], name=row["name"], reason=item[1], detail=item[2]
                ),
            )
        )
    found.sort(key=lambda pair: pair[0])
    return [attention for _, attention in found[:_ATTENTION_LIMIT]]
