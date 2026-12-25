"""Ручки истории запусков: список с фильтрами и запуск с шагами."""

from datetime import datetime
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Depends, Path, Query, status

from allautimize.application.endpoints.v1.dependencies import current_user, verify_origin
from allautimize.application.models.api.common import Error
from allautimize.application.models.api.executions import (
    ExecutionDetail,
    ExecutionPage,
    ExecutionStatus,
    ExecutionSummary,
)
from allautimize.application.models.db import executions as db_executions
from allautimize.application.models.db import users as db
from allautimize.application.services.executions import ExecutionService
from allautimize.core.models.base.request_id_route import RequestIDRoute

__all__ = ["router"]

router = APIRouter(
    prefix="/api/v1/executions",
    tags=["Executions"],
    route_class=RequestIDRoute,
    dependencies=[Depends(verify_origin)],
)

_ACCESS = {
    status.HTTP_401_UNAUTHORIZED: {"model": Error},
    status.HTTP_403_FORBIDDEN: {"model": Error},
}
_NOT_FOUND = {**_ACCESS, status.HTTP_404_NOT_FOUND: {"model": Error}}


@router.get(
    "",
    response_model=ExecutionPage,
    operation_id="listExecutions",
    summary="История запусков",
    responses=_ACCESS,
)
@inject
async def list_executions(
    service: FromDishka[ExecutionService],
    user: db.User = Depends(current_user),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    automation_id: UUID | None = Query(default=None),
    group_id: UUID | None = Query(
        default=None, description="Пространство: группа; без него — личное"
    ),
    status_: ExecutionStatus | None = Query(default=None, alias="status"),
    started_from: datetime | None = Query(default=None, alias="from"),
    started_to: datetime | None = Query(default=None, alias="to"),
) -> ExecutionPage:
    """Новые первыми. Администратор видит запуски всех пользователей.

    ``from`` включительно, ``to`` — не включая.
    """
    rows, total = await service.list_page(
        user,
        automation_id,
        db_executions.ExecutionStatus(str(status_)) if status_ else None,
        started_from,
        started_to,
        limit,
        offset,
        group_id,
    )
    return ExecutionPage(
        items=[ExecutionSummary.from_row(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/{execution_id}",
    response_model=ExecutionDetail,
    operation_id="getExecution",
    summary="Детали запуска с шагами",
    responses=_NOT_FOUND,
)
@inject
async def get_execution(
    service: FromDishka[ExecutionService],
    execution_id: UUID = Path(),
    user: db.User = Depends(current_user),
) -> ExecutionDetail:
    """Шаги привязаны к ``node_id`` — на схеме версии можно подсветить пройденные и упавшие узлы."""
    return ExecutionDetail.from_detail(await service.get(user, execution_id))
