"""Шаблон по ссылке: страница шаблона и копия (v0.20). Ссылку создаёт /automations/{id}/share."""

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Depends, Path, status

from allautimize.application.endpoints.v1.dependencies import current_user, verify_origin
from allautimize.application.models.api.automations import Automation
from allautimize.application.models.api.common import Error
from allautimize.application.models.api.templates import TemplateCopy, TemplatePreview
from allautimize.application.models.db import users as db
from allautimize.application.services.templates import TemplateService
from allautimize.core.models.base.request_id_route import RequestIDRoute

__all__ = ["router"]

router = APIRouter(
    prefix="/api/v1/templates",
    tags=["Automations"],
    route_class=RequestIDRoute,
    dependencies=[Depends(verify_origin)],
)

_NOT_FOUND = {
    status.HTTP_401_UNAUTHORIZED: {"model": Error},
    status.HTTP_403_FORBIDDEN: {"model": Error},
    status.HTTP_404_NOT_FOUND: {"model": Error},
}
_TOKEN = Path(max_length=64, description="Код ссылки")


@router.get(
    "/{token}",
    response_model=TemplatePreview,
    operation_id="getTemplate",
    summary="Шаблон по ссылке",
    responses=_NOT_FOUND,
)
@inject
async def get_template(
    service: FromDishka[TemplateService],
    token: str = _TOKEN,
    user: db.User = Depends(current_user),
) -> TemplatePreview:
    """Ссылка отключена или автоматизация удалена — 404."""
    template, needs = await service.preview(token)
    return TemplatePreview(
        token=template.token,
        name=template.name,
        description=template.description,
        author_name=template.author_name,
        graph=template.graph,
        needs=needs,
        updated_at=template.updated_at,
    )


@router.post(
    "/{token}/copy",
    response_model=Automation,
    status_code=status.HTTP_201_CREATED,
    operation_id="copyTemplate",
    summary="Создать автоматизацию из шаблона",
    responses=_NOT_FOUND,
)
@inject
async def copy_template(
    body: TemplateCopy,
    service: FromDishka[TemplateService],
    token: str = _TOKEN,
    user: db.User = Depends(current_user),
) -> Automation:
    """Выключенная автоматизация с черновиком из шаблона; подключения выбрать самому."""
    row = await service.copy(user, token, body.group_id)
    return Automation.from_row(row, None)
