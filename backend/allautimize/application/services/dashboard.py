"""Дашборд на главной (ТЗ «удобство», этап 6): сводка пространства за неделю."""

from uuid import UUID

from allautimize.application.models.db.dashboard import Dashboard
from allautimize.application.models.db.users import User
from allautimize.application.repositories.postgresql.dashboard import DashboardRepository
from allautimize.application.services.access import AccessService, Need

__all__ = ["DashboardService"]


class DashboardService:
    """Сводка личного пространства или группы."""

    def __init__(self, access: AccessService, dashboard: DashboardRepository) -> None:
        """Init."""
        self._access = access
        self._dashboard = dashboard

    async def summary(self, user: User, group_id: UUID | None) -> Dashboard:
        """Запуски, расходы ИИ и «требуют внимания» за 7 дней.

        Raises:
            EmptyResult: Человек не в группе (404).
        """
        if group_id is not None:
            await self._access.group(user, group_id, Need.READ)
        return await self._dashboard.summary(self._access.scope(user), group_id)
