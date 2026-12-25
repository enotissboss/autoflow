"""Дашборд на главной: сводка пространства за неделю (контракт v0.20)."""

from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Depends, Query, status

from allautimize.application.endpoints.v1.dependencies import current_user, verify_origin
from allautimize.application.models.api.common import Error
from allautimize.application.models.api.dashboard import Dashboard
from allautimize.application.models.db import users as db
from allautimize.application.services.dashboard import DashboardService
from allautimize.core.models.base.request_id_route import RequestIDRoute

__all__ = ["router"]

router = APIRouter(
    prefix="/api/v1/dashboard",
    tags=["Automations"],
    route_class=RequestIDRoute,
    dependencies=[Depends(verify_origin)],
)


@router.get(
    "",
    response_model=Dashboard,
    operation_id="getDashboard",
    summary="Сводка пространства за 7 дней",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": Error},
        status.HTTP_403_FORBIDDEN: {"model": Error},
        status.HTTP_404_NOT_FOUND: {"model": Error},
    },
)
@inject
async def get_dashboard(
    service: FromDishka[DashboardService],
    user: db.User = Depends(current_user),
    group_id: UUID | None = Query(
        default=None, description="Пространство: группа; без него — личное"
    ),
) -> Dashboard:
    """Запуски по дням (без тестовых), расходы ИИ, счётчики и что требует внимания."""
    return await service.summary(user, group_id)
