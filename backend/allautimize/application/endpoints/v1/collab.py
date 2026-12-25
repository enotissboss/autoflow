"""WebSocket совместной правки групповой автоматизации: присутствие, курсоры, черновик на Yjs.

``/api/v1/collab/{automation_id}`` — сессия из cookie, роль в группе проверяется до подключения
и дальше в хабе. Личные автоматизации здесь не открываются: у них сохранение с ревизией.
Протокол (JSON): см. ``application/collab/hub.py`` и ``frontend/src/features/collab``.
"""

from typing import Any
from uuid import UUID

from dishka import AsyncContainer
from fastapi import APIRouter, WebSocket
from pydantic import ValidationError

from allautimize.application.auth.service import AuthService
from allautimize.application.collab.hub import CollabHub
from allautimize.application.endpoints.v1.dependencies import SESSION_COOKIE
from allautimize.application.models.app.graph import Graph
from allautimize.application.models.db.users import User, UserStatus
from allautimize.application.repositories.postgresql.automations import AutomationRepository
from allautimize.application.services.access import AccessService, Need
from allautimize.core.logger import get_logger
from allautimize.core.models.exceptions.base import BaseAPIException
from allautimize.core.models.exceptions.repository import EmptyResult
from allautimize.core.settings import settings

__all__ = ["router", "create_hub"]

router = APIRouter()
logger = get_logger(__name__)


async def _role(
    container: AsyncContainer, user: User, automation_id: UUID, session: str
) -> str | None:
    """Role now; ``None`` — no access, the session ended or the user is not active."""
    async with container() as request:
        auth = await request.get(AuthService)
        fresh = await auth.get_session_user(session)
        if fresh is None or fresh.id != user.id or fresh.status != UserStatus.ACTIVE:
            return None
        access = await request.get(AccessService)
        try:
            row = await access.automation(fresh, automation_id, Need.READ)
        except (EmptyResult, BaseAPIException):
            return None
        return row.my_role if row.group_id is not None else None


def create_hub(container: AsyncContainer, redis: Any) -> CollabHub:
    """The hub of the process with callbacks to the database."""

    async def check_role(user: User, automation_id: UUID, session: str) -> str | None:
        return await _role(container, user, automation_id, session)

    async def load_draft(automation_id: UUID) -> dict[str, Any]:
        async with container() as request:
            repo = await request.get(AutomationRepository)
            return (await repo.get(automation_id, None)).draft_graph

    async def save_draft(automation_id: UUID, graph: dict[str, Any], user_id: UUID | None) -> None:
        try:
            Graph.model_validate(graph)  # то же, что проверяет PUT /draft по форме
        except ValidationError:
            logger.warning(
                "Collab draft does not fit the graph schema, not saved.",
                extra={"context": {"automation_id": str(automation_id)}},
            )
            return
        async with container() as request:
            repo = await request.get(AutomationRepository)
            await repo.save_collab_draft(automation_id, graph)
            if user_id is not None:
                await repo.mark_author(automation_id, user_id)

    return CollabHub(redis, check_role, load_draft, save_draft)


@router.websocket("/api/v1/collab/{automation_id}")
async def collab(ws: WebSocket, automation_id: UUID) -> None:
    """Комната автоматизации группы (наблюдатель только смотрит и показывает курсор)."""
    origin = ws.headers.get("origin")
    if origin is not None and origin not in settings.AUTH.ALLOWED_ORIGINS:
        await ws.close(code=4403, reason="origin")
        return
    session = ws.cookies.get(SESSION_COOKIE) or ""
    container: AsyncContainer = ws.app.state.dishka_container
    async with container() as request:
        user = await (await request.get(AuthService)).get_session_user(session)
    if user is None or user.status != UserStatus.ACTIVE:
        await ws.close(code=4401, reason="unauthorized")
        return
    role = await _role(container, user, automation_id, session)
    if role is None:
        await ws.close(code=4404, reason="not_found")
        return
    await ws.accept()
    hub: CollabHub = ws.app.state.collab_hub
    await hub.serve(ws, user, automation_id, role, session)
