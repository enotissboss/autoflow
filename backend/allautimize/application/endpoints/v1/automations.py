"""Ручки автоматизаций: CRUD, черновик, публикация, включение, тестовый запуск."""

from typing import Literal
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Depends, Path, Query, Request, Response, status

from allautimize.application.endpoints.v1.dependencies import current_user, verify_origin
from allautimize.application.models.api.automations import (
    Automation,
    AutomationCreate,
    AutomationMove,
    AutomationPage,
    AutomationStatus,
    AutomationSummary,
    AutomationUpdate,
    AutomationVersion,
    AutomationVersionDetail,
    Draft,
    DraftUpdate,
    RecentAutomation,
    TestRunRequest,
    TestRunResponse,
)
from allautimize.application.models.api.common import Error
from allautimize.application.models.api.templates import TemplateLink
from allautimize.application.models.db import users as db
from allautimize.application.services.automations import AutomationService
from allautimize.application.services.templates import TemplateService
from allautimize.core.models.base.request_id_route import RequestIDRoute
from allautimize.core.models.exceptions.base import ValidationFailedError

__all__ = ["router"]

router = APIRouter(
    prefix="/api/v1/automations",
    tags=["Automations"],
    route_class=RequestIDRoute,
    dependencies=[Depends(verify_origin)],
)

_ACCESS = {
    status.HTTP_401_UNAUTHORIZED: {"model": Error},
    status.HTTP_403_FORBIDDEN: {"model": Error},
}
_NOT_FOUND = {**_ACCESS, status.HTTP_404_NOT_FOUND: {"model": Error}}
_INVALID = {status.HTTP_422_UNPROCESSABLE_ENTITY: {"model": Error}}
_CONFLICT = {status.HTTP_409_CONFLICT: {"model": Error}}


def _request_id(request: Request) -> str | None:
    """Id of the request: it goes into the messages to the executor."""
    return getattr(request.state, "request_id", None)


@router.get(
    "",
    response_model=AutomationPage,
    operation_id="listAutomations",
    summary="Список автоматизаций текущего пользователя",
    responses=_ACCESS,
)
@inject
async def list_automations(
    service: FromDishka[AutomationService],
    user: db.User = Depends(current_user),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status_: AutomationStatus | None = Query(default=None, alias="status"),
    search: str | None = Query(default=None, description="Поиск по названию"),
    group_id: UUID | None = Query(
        default=None, description="Пространство: группа; без него — личное"
    ),
    owner_kind: Literal["person", "group"] | None = Query(
        default=None, description="Режим администратора: только личные или только групповые"
    ),
) -> AutomationPage:
    """Свежие изменения сверху. В режиме администратора «Личное» — все автоматизации сервиса."""
    rows, total = await service.list_page(
        user, group_id, status_, search, limit, offset, owner_kind
    )
    return AutomationPage(
        items=[AutomationSummary.from_row(row, last) for row, last in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/recent",
    response_model=list[RecentAutomation],
    operation_id="listRecentAutomations",
    summary="«Недавние» текущего пространства",
    responses=_ACCESS,
)
@inject
async def list_recent(
    service: FromDishka[AutomationService],
    user: db.User = Depends(current_user),
    group_id: UUID | None = Query(
        default=None, description="Пространство: группа; без него — личное"
    ),
) -> list[RecentAutomation]:
    """До 5 последних открытых: только существующие, доступные и этого пространства."""
    rows = await service.recent(user, group_id)
    return [RecentAutomation.model_validate(r.model_dump()) for r in rows]


@router.post(
    "/{automation_id}/opened",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="markAutomationOpened",
    summary="Редактор открыт (для «Недавних»)",
    responses=_NOT_FOUND,
)
@inject
async def mark_opened(
    automation_id: UUID,
    service: FromDishka[AutomationService],
    user: db.User = Depends(current_user),
) -> Response:
    """Чужая — 404."""
    await service.opened(user, automation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "",
    response_model=Automation,
    status_code=status.HTTP_201_CREATED,
    operation_id="createAutomation",
    summary="Создать автоматизацию с пустым черновиком",
    responses={**_ACCESS, **_INVALID},
)
@inject
async def create_automation(
    body: AutomationCreate,
    service: FromDishka[AutomationService],
    user: db.User = Depends(current_user),
) -> Automation:
    """Новая выключенная автоматизация без версий."""
    return Automation.from_row(
        *await service.create(user, body.name, body.description, body.group_id)
    )


@router.get(
    "/{automation_id}",
    response_model=Automation,
    operation_id="getAutomation",
    summary="Автоматизация с черновиком схемы",
    responses=_NOT_FOUND,
)
@inject
async def get_automation(
    automation_id: UUID,
    service: FromDishka[AutomationService],
    user: db.User = Depends(current_user),
) -> Automation:
    """Чужая автоматизация — 404."""
    return Automation.from_row(*await service.get(user, automation_id))


@router.patch(
    "/{automation_id}",
    response_model=Automation,
    operation_id="updateAutomation",
    summary="Изменить название или описание",
    responses={**_NOT_FOUND, **_INVALID},
)
@inject
async def update_automation(
    automation_id: UUID,
    body: AutomationUpdate,
    service: FromDishka[AutomationService],
    user: db.User = Depends(current_user),
) -> Automation:
    """Не переданное поле не меняется."""
    return Automation.from_row(
        *await service.update(user, automation_id, body.name, body.description)
    )


@router.delete(
    "/{automation_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="deleteAutomation",
    summary="Удалить автоматизацию",
    responses={**_NOT_FOUND, **_CONFLICT},
)
@inject
async def delete_automation(
    automation_id: UUID,
    service: FromDishka[AutomationService],
    user: db.User = Depends(current_user),
) -> Response:
    """Активную удалить нельзя (409) — сначала выключить."""
    await service.delete(user, automation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{automation_id}/move",
    response_model=Automation,
    operation_id="moveAutomation",
    summary="Перенести личную автоматизацию в группу",
    responses={**_NOT_FOUND, **_CONFLICT, **_INVALID},
)
@inject
async def move_automation(
    automation_id: UUID,
    body: AutomationMove,
    service: FromDishka[AutomationService],
    user: db.User = Depends(current_user),
) -> Automation:
    """Только выключенную; история и версии переезжают, подключения заменяются на групповые."""
    return Automation.from_row(
        *await service.move_to_group(user, automation_id, body.group_id, body.credentials)
    )


@router.post(
    "/{automation_id}/copy",
    response_model=Automation,
    status_code=status.HTTP_201_CREATED,
    operation_id="copyAutomation",
    summary="Копия схемы в личные автоматизации",
    responses=_NOT_FOUND,
)
@inject
async def copy_automation(
    automation_id: UUID,
    service: FromDishka[AutomationService],
    user: db.User = Depends(current_user),
) -> Automation:
    """Без подключений и истории — из группы в личное только так."""
    return Automation.from_row(*await service.copy_to_personal(user, automation_id))


@router.put(
    "/{automation_id}/draft",
    response_model=Draft,
    operation_id="saveDraft",
    summary="Сохранить черновик схемы",
    responses={**_NOT_FOUND, **_CONFLICT, **_INVALID},
)
@inject
async def save_draft(
    automation_id: UUID,
    body: DraftUpdate,
    service: FromDishka[AutomationService],
    user: db.User = Depends(current_user),
) -> Draft:
    """Проверяется только структура; 409, если ревизия уже не ``base_revision``."""
    row = await service.save_draft(user, automation_id, body.graph, body.base_revision)
    return Draft.from_row(row)


@router.post(
    "/{automation_id}/publish",
    response_model=AutomationVersion,
    status_code=status.HTTP_201_CREATED,
    operation_id="publishDraft",
    summary="Опубликовать черновик как новую версию",
    responses={**_NOT_FOUND, **_INVALID},
)
@inject
async def publish_draft(
    automation_id: UUID,
    request: Request,
    service: FromDishka[AutomationService],
    user: db.User = Depends(current_user),
) -> AutomationVersion:
    """Полная проверка; активная автоматизация сразу переключается на новую версию."""
    version = await service.publish(user, automation_id, _request_id(request))
    return AutomationVersion.from_row(version)


@router.get(
    "/{automation_id}/versions/{version}",
    response_model=AutomationVersionDetail,
    operation_id="getVersion",
    summary="Схема конкретной версии (только чтение)",
    responses=_NOT_FOUND,
)
@inject
async def get_version(
    automation_id: UUID,
    service: FromDishka[AutomationService],
    user: db.User = Depends(current_user),
    version: int = Path(ge=1),
) -> AutomationVersionDetail:
    """Схема той версии, которая выполнялась."""
    return AutomationVersionDetail.from_detail(
        await service.get_version(user, automation_id, version)
    )


@router.post(
    "/{automation_id}/activate",
    response_model=Automation,
    operation_id="activateAutomation",
    summary="Включить автоматизацию (последняя опубликованная версия)",
    responses={**_NOT_FOUND, **_CONFLICT},
)
@inject
async def activate_automation(
    automation_id: UUID,
    request: Request,
    service: FromDishka[AutomationService],
    user: db.User = Depends(current_user),
) -> Automation:
    """409, если опубликованных версий нет."""
    return Automation.from_row(*await service.activate(user, automation_id, _request_id(request)))


@router.post(
    "/{automation_id}/deactivate",
    response_model=Automation,
    operation_id="deactivateAutomation",
    summary="Выключить автоматизацию",
    responses=_NOT_FOUND,
)
@inject
async def deactivate_automation(
    automation_id: UUID,
    request: Request,
    service: FromDishka[AutomationService],
    user: db.User = Depends(current_user),
) -> Automation:
    """Выключенная остаётся выключенной."""
    return Automation.from_row(*await service.deactivate(user, automation_id, _request_id(request)))


@router.post(
    "/{automation_id}/test-run",
    response_model=TestRunResponse,
    status_code=status.HTTP_202_ACCEPTED,
    operation_id="testRun",
    summary="Тестовый запуск с заданными входными данными",
    responses={**_NOT_FOUND, **_INVALID},
)
@inject
async def test_run(
    automation_id: UUID,
    body: TestRunRequest,
    request: Request,
    service: FromDishka[AutomationService],
    user: db.User = Depends(current_user),
) -> TestRunResponse:
    """Запуск асинхронный — дальше опрашивать ``GET /api/v1/executions/{execution_id}``."""
    if body.source == "version" and body.version is None:
        raise ValidationFailedError(
            [
                {
                    "loc": ["body", "version"],
                    "msg": "Обязателен при source=version",
                    "type": "missing",
                }
            ]
        )
    version = body.version if body.source == "version" else None
    execution_id = await service.test_run(
        user,
        automation_id,
        version,
        body.trigger_payload,
        _request_id(request),
        body.trigger_node_id,
    )
    return TestRunResponse(execution_id=execution_id)


@router.post(
    "/{automation_id}/share",
    response_model=TemplateLink,
    operation_id="shareTemplate",
    summary="Поделиться шаблоном: ссылка на снимок схемы без подключений",
    responses=_NOT_FOUND,
)
@inject
async def share_template(
    automation_id: UUID,
    service: FromDishka[TemplateService],
    user: db.User = Depends(current_user),
) -> TemplateLink:
    """Владелец или редактор; повторно — обновить снимок (ссылка та же)."""
    return TemplateLink.from_row(await service.share(user, automation_id))


@router.get(
    "/{automation_id}/share",
    response_model=TemplateLink | None,
    operation_id="getTemplateLink",
    summary="Действующая ссылка на шаблон (null — нет)",
    responses=_NOT_FOUND,
)
@inject
async def get_template_link(
    automation_id: UUID,
    service: FromDishka[TemplateService],
    user: db.User = Depends(current_user),
) -> TemplateLink | None:
    """Ссылки нет — null."""
    row = await service.link(user, automation_id)
    return TemplateLink.from_row(row) if row is not None else None


@router.delete(
    "/{automation_id}/share",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="revokeTemplateLink",
    summary="Отключить ссылку на шаблон",
    responses=_NOT_FOUND,
)
@inject
async def revoke_template_link(
    automation_id: UUID,
    service: FromDishka[TemplateService],
    user: db.User = Depends(current_user),
) -> Response:
    """По старой ссылке шаблон больше не откроется."""
    await service.revoke(user, automation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
