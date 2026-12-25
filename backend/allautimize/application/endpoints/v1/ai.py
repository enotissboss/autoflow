"""Ручки ИИ: расходы ключа OpenRouter и список моделей (контракт v0.9). Ключ не отдаётся."""

import json
from collections.abc import AsyncIterator
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Depends, File, Form, Query, Response, UploadFile, status
from fastapi.responses import StreamingResponse

from allautimize.application.endpoints.v1.dependencies import current_user, verify_origin
from allautimize.application.models.api.ai import (
    AiCredits,
    AiKeyUsage,
    AiModel,
    AiSpending,
    AssistantMessage,
    AutomationAiSpending,
)
from allautimize.application.models.api.common import Error
from allautimize.application.models.db import users as db
from allautimize.application.services.ai import AiService
from allautimize.application.services.assistant import AssistantFile, AssistantService
from allautimize.core.models.base.request_id_route import RequestIDRoute

__all__ = ["router"]

router = APIRouter(
    prefix="/api/v1",
    tags=["AI"],
    route_class=RequestIDRoute,
    dependencies=[Depends(verify_origin)],
)

_ACCESS = {
    status.HTTP_401_UNAUTHORIZED: {"model": Error},
    status.HTTP_403_FORBIDDEN: {"model": Error},
}


@router.get(
    "/credentials/{credential_id}/ai-spending",
    response_model=AiSpending,
    operation_id="getAiSpending",
    summary="Расходы ключа OpenRouter и автоматизаций",
    responses={
        **_ACCESS,
        status.HTTP_404_NOT_FOUND: {"model": Error},
        status.HTTP_422_UNPROCESSABLE_ENTITY: {"model": Error},
    },
)
@inject
async def get_ai_spending(
    credential_id: UUID,
    service: FromDishka[AiService],
    user: db.User = Depends(current_user),
    refresh: bool = Query(default=False, description="Спросить OpenRouter заново, мимо кэша"),
) -> AiSpending:
    """Данные OpenRouter кэшируются на несколько минут; ключ не принят — ``error``, не ошибка."""
    spending = await service.spending(user, credential_id, refresh)
    return AiSpending(
        key=AiKeyUsage.model_validate(spending.key) if spending.key else None,
        credits=AiCredits.model_validate(spending.credits) if spending.credits else None,
        error=spending.error,
        fetched_at=spending.fetched_at,
        month_start=spending.month_start,
        automations_total=round(sum(row.cost for row in spending.automations), 6),
        automations_requests=sum(row.requests for row in spending.automations),
        automations=[
            AutomationAiSpending.model_validate(row.model_dump()) for row in spending.automations
        ],
    )


@router.get(
    "/ai/models",
    response_model=list[AiModel],
    operation_id="listAiModels",
    summary="Модели OpenRouter с ценами",
    responses={**_ACCESS, status.HTTP_503_SERVICE_UNAVAILABLE: {"model": Error}},
)
@inject
async def list_ai_models(
    service: FromDishka[AiService],
    _: db.User = Depends(current_user),
) -> list[AiModel]:
    """Каталог OpenRouter, кэш около часа; цены — $ за 1M токенов."""
    return [AiModel.model_validate(model.model_dump()) for model in await service.models()]


_CHAT = {**_ACCESS, status.HTTP_404_NOT_FOUND: {"model": Error}}


@router.get(
    "/automations/{automation_id}/assistant/history",
    response_model=list[AssistantMessage],
    operation_id="getAssistantHistory",
    summary="Чат «Помощи ИИ» об автоматизации (свой, 30 дней)",
    responses=_CHAT,
)
@inject
async def assistant_history(
    automation_id: UUID,
    service: FromDishka[AssistantService],
    user: db.User = Depends(current_user),
) -> list[AssistantMessage]:
    """Последние 50 сообщений, старые первыми."""
    rows = await service.history(user, automation_id)
    return [AssistantMessage.model_validate(r.model_dump()) for r in rows]


@router.delete(
    "/automations/{automation_id}/assistant/history",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="clearAssistantHistory",
    summary="Очистить чат «Помощи ИИ»",
    responses=_CHAT,
)
@inject
async def clear_assistant_history(
    automation_id: UUID,
    service: FromDishka[AssistantService],
    user: db.User = Depends(current_user),
) -> Response:
    """Только свой чат."""
    await service.clear(user, automation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/automations/{automation_id}/assistant",
    operation_id="askAssistant",
    summary="Спросить «Помощь ИИ» (ответ потоком SSE)",
    responses={
        **_CHAT,
        status.HTTP_422_UNPROCESSABLE_ENTITY: {"model": Error},
        status.HTTP_429_TOO_MANY_REQUESTS: {"model": Error},
    },
)
@inject
async def ask_assistant(
    automation_id: UUID,
    service: FromDishka[AssistantService],
    user: db.User = Depends(current_user),
    message: str = Form(default=""),
    credential_id: UUID | None = Form(default=None),
    model: str | None = Form(default=None),
    graph: str | None = Form(default=None, description="Схема на холсте сейчас (JSON)"),
    files: list[UploadFile] = File(default_factory=list),
) -> StreamingResponse:
    """Ошибки проверки — обычные HTTP-ошибки; дальше события delta / graph / done / error."""
    attached = [
        AssistantFile(
            f.filename or "файл", f.content_type or "", await f.read(10 * 1024 * 1024 + 1)
        )
        for f in files[:6]
    ]
    job = await service.prepare(user, automation_id, message, credential_id, model, graph, attached)

    async def events() -> AsyncIterator[str]:
        async for kind, value in service.run(job):
            yield f"event: {kind}\ndata: {json.dumps(value, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
