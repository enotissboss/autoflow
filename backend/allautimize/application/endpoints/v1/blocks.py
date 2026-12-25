"""Каталог блоков для редактора схем."""

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Depends, status

from allautimize.application.endpoints.v1.dependencies import current_user
from allautimize.application.models.api.blocks import BlockDefinition
from allautimize.application.models.api.common import Error
from allautimize.application.services.blocks import BlockService
from allautimize.core.models.base.request_id_route import RequestIDRoute

__all__ = ["router"]

router = APIRouter(
    prefix="/api/v1/blocks",
    tags=["Blocks"],
    route_class=RequestIDRoute,
    dependencies=[Depends(current_user)],
)


@router.get(
    "",
    response_model=list[BlockDefinition],
    operation_id="listBlocks",
    summary="Каталог блоков для редактора схем",
    responses={
        status.HTTP_401_UNAUTHORIZED: {"model": Error},
        status.HTTP_403_FORBIDDEN: {"model": Error},
    },
)
@inject
async def list_blocks(service: FromDishka[BlockService]) -> list[BlockDefinition]:
    """Палитра: ``settings_schema`` — форма настроек, ``output_schema`` — подсказки шаблонов."""
    return service.list_definitions()
