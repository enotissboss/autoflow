"""Ручки администратора: заявки на доступ, пользователи, проверка системы, архив схем."""

from dataclasses import asdict
from datetime import UTC, datetime
from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Depends, Query, Request, Response, status

from allautimize.application.auth.service import AuthService
from allautimize.application.endpoints.v1.dependencies import (
    require_admin,
    require_superadmin,
    verify_origin,
)
from allautimize.application.models.api.admin import (
    AdminRoleUpdate,
    AdminUser,
    AdminUserPage,
    ArchivedSchema,
    ArchivedSchemaDetail,
    ArchivedSchemaPage,
    ArchiveRestoreResult,
    SuperadminOffer,
)
from allautimize.application.models.api.auth import User, UserStatus
from allautimize.application.models.api.common import Error
from allautimize.application.models.api.system import SystemCheck, SystemCheckItem
from allautimize.application.models.db import users as db
from allautimize.application.repositories.postgresql.users import UserRepository
from allautimize.application.services.archive import ArchiveService
from allautimize.application.services.system_check import SystemCheckService
from allautimize.core.models.base.request_id_route import RequestIDRoute

__all__ = ["router"]

router = APIRouter(
    prefix="/api/v1/admin",
    tags=["Admin"],
    route_class=RequestIDRoute,
    dependencies=[Depends(verify_origin)],
)

_ACCESS_ERRORS = {
    status.HTTP_401_UNAUTHORIZED: {"model": Error},
    status.HTTP_403_FORBIDDEN: {"model": Error},
}


@router.get(
    "/users",
    response_model=AdminUserPage,
    operation_id="listUsers",
    summary="Пользователи и заявки на доступ (только администратор)",
    responses=_ACCESS_ERRORS,
)
@inject
async def list_users(
    auth: FromDishka[AuthService],
    _: db.User = Depends(require_admin),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    status_: UserStatus | None = Query(
        default=None, alias="status", description="pending — заявки, ожидающие решения"
    ),
    search: str | None = Query(default=None, description="Поиск по имени или username"),
) -> AdminUserPage:
    """Страница пользователей, новые первыми."""
    rows, total = await auth.list_users(status_, search, limit, offset)
    return AdminUserPage(
        items=[AdminUser.from_admin_row(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/users/{user_id}/approve",
    response_model=AdminUser,
    operation_id="approveUser",
    summary="Открыть доступ (pending или blocked → active)",
    responses={**_ACCESS_ERRORS, status.HTTP_404_NOT_FOUND: {"model": Error}},
)
@inject
async def approve_user(
    user_id: UUID,
    auth: FromDishka[AuthService],
    admin: db.User = Depends(require_admin),
) -> AdminUser:
    """Пользователю придёт уведомление в бот входа."""
    return AdminUser.from_admin_row(await auth.approve(user_id, admin))


@router.post(
    "/users/{user_id}/block",
    response_model=AdminUser,
    operation_id="blockUser",
    summary="Отклонить заявку или заблокировать (→ blocked)",
    responses={
        **_ACCESS_ERRORS,
        status.HTTP_404_NOT_FOUND: {"model": Error},
        status.HTTP_409_CONFLICT: {"model": Error},
    },
)
@inject
async def block_user(
    user_id: UUID,
    request: Request,
    auth: FromDishka[AuthService],
    admin: db.User = Depends(require_admin),
) -> AdminUser:
    """Сессии пользователя завершаются, активные автоматизации выключаются. Себя — 409."""
    request_id = getattr(request.state, "request_id", None)
    return AdminUser.from_admin_row(await auth.block(user_id, admin, request_id))


@router.get(
    "/admins",
    response_model=list[User],
    operation_id="listAdmins",
    summary="Администраторы и главный владелец",
    responses=_ACCESS_ERRORS,
)
@inject
async def list_admins(
    users: FromDishka[UserRepository], _: db.User = Depends(require_admin)
) -> list[User]:
    """Главный владелец первым."""
    return [User.from_row(u) for u in await users.list_admins()]


@router.post(
    "/users/{user_id}/role",
    response_model=User,
    operation_id="setAdminRole",
    summary="Назначить или снять администратора (главный владелец)",
    responses={
        **_ACCESS_ERRORS,
        status.HTTP_404_NOT_FOUND: {"model": Error},
        status.HTTP_409_CONFLICT: {"model": Error},
    },
)
@inject
async def set_admin_role(
    user_id: UUID,
    body: AdminRoleUpdate,
    auth: FromDishka[AuthService],
    superadmin: db.User = Depends(require_superadmin),
) -> User:
    """Человеку — сообщение в бот входа. Админа из настроек сервера не снять (409)."""
    return User.from_row(await auth.set_admin_role(superadmin, user_id, body.admin))


@router.post(
    "/superadmin/offer",
    response_model=User,
    operation_id="offerSuperadmin",
    summary="Предложить главное владение администратору",
    responses={
        **_ACCESS_ERRORS,
        status.HTTP_404_NOT_FOUND: {"model": Error},
        status.HTTP_409_CONFLICT: {"model": Error},
    },
)
@inject
async def offer_superadmin(
    body: SuperadminOffer,
    auth: FromDishka[AuthService],
    superadmin: db.User = Depends(require_superadmin),
) -> User:
    """Новый главный владелец подтверждает сам (POST /auth/superadmin/accept)."""
    return User.from_row(await auth.offer_superadmin(superadmin, body.username))


@router.get(
    "/system-check",
    response_model=SystemCheck,
    operation_id="systemCheck",
    summary="Проверка системы: подключения, executor, триггеры, запуски (только администратор)",
    responses=_ACCESS_ERRORS,
)
@inject
async def system_check(
    service: FromDishka[SystemCheckService],
    _: db.User = Depends(require_admin),
) -> SystemCheck:
    """Всегда 200: что не работает — в ``checks`` с ``ok: false``."""
    items = [SystemCheckItem(**asdict(item)) for item in await service.run()]
    return SystemCheck(checked_at=datetime.now(UTC), ok=all(i.ok for i in items), checks=items)


_NOT_FOUND = {**_ACCESS_ERRORS, status.HTTP_404_NOT_FOUND: {"model": Error}}


@router.get(
    "/archive",
    response_model=ArchivedSchemaPage,
    operation_id="listArchivedSchemas",
    summary="Архив схем удалённых автоматизаций (только администратор)",
    responses=_ACCESS_ERRORS,
)
@inject
async def list_archive(
    service: FromDishka[ArchiveService],
    _: db.User = Depends(require_admin),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    search: str | None = Query(default=None, description="Поиск по названию, владельцу, группе"),
) -> ArchivedSchemaPage:
    """Недавно удалённые первыми."""
    rows, total = await service.list_page(search, limit, offset)
    return ArchivedSchemaPage(
        items=[ArchivedSchema.model_validate(row.model_dump()) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/archive/{archive_id}",
    response_model=ArchivedSchemaDetail,
    operation_id="getArchivedSchema",
    summary="Схема из архива (только чтение)",
    responses=_NOT_FOUND,
)
@inject
async def get_archived(
    archive_id: UUID,
    service: FromDishka[ArchiveService],
    _: db.User = Depends(require_admin),
) -> ArchivedSchemaDetail:
    """Последний черновик без id подключений; подключения блоков — тип и имя."""
    return ArchivedSchemaDetail.model_validate((await service.get(archive_id)).model_dump())


@router.post(
    "/archive/{archive_id}/restore",
    response_model=ArchiveRestoreResult,
    operation_id="restoreArchivedSchema",
    summary="Вернуть схему владельцу новой выключенной автоматизацией",
    responses={**_NOT_FOUND, status.HTTP_409_CONFLICT: {"model": Error}},
)
@inject
async def restore_archived(
    archive_id: UUID,
    service: FromDishka[ArchiveService],
    admin: db.User = Depends(require_admin),
) -> ArchiveRestoreResult:
    """Без истории и подключений; запись в архиве остаётся. Владельца нет — 409."""
    automation = await service.restore(admin, archive_id)
    return ArchiveRestoreResult(automation_id=automation.id)


@router.delete(
    "/archive/{archive_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="deleteArchivedSchema",
    summary="Удалить схему из архива насовсем",
    responses=_NOT_FOUND,
)
@inject
async def delete_archived(
    archive_id: UUID,
    service: FromDishka[ArchiveService],
    admin: db.User = Depends(require_admin),
) -> Response:
    """Без возврата; действие пишется в журнал."""
    await service.delete(admin, archive_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
