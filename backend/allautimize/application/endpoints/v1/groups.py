"""Ручки групп: состав и роли, приглашения, передача владения, удаление (в архив)."""

from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Depends, Query, Response, status

from allautimize.application.endpoints.v1.dependencies import (
    current_user,
    require_admin,
    verify_origin,
)
from allautimize.application.models.api.common import Error
from allautimize.application.models.api.groups import (
    AuditEntry,
    AuditPage,
    CredentialRequest,
    Group,
    GroupCreate,
    GroupDelete,
    GroupDetail,
    GroupInvite,
    GroupInviteCreate,
    GroupInviteCreated,
    GroupList,
    GroupMember,
    GroupUpdate,
    InvitePreview,
    MemberRoleUpdate,
    OwnerOffer,
)
from allautimize.application.models.db import users as db
from allautimize.application.models.db.groups import GroupRole
from allautimize.application.services.avatars import AvatarService
from allautimize.application.services.groups import GroupService
from allautimize.core.models.base.request_id_route import RequestIDRoute
from allautimize.core.models.exceptions.base import NotFoundError

__all__ = ["router", "invites_router"]

router = APIRouter(
    prefix="/api/v1/groups",
    tags=["Groups"],
    route_class=RequestIDRoute,
    dependencies=[Depends(verify_origin)],
)
invites_router = APIRouter(
    prefix="/api/v1/invites",
    tags=["Groups"],
    route_class=RequestIDRoute,
    dependencies=[Depends(verify_origin)],
)

_ACCESS = {
    status.HTTP_401_UNAUTHORIZED: {"model": Error},
    status.HTTP_403_FORBIDDEN: {"model": Error},
}
_NOT_FOUND = {**_ACCESS, status.HTTP_404_NOT_FOUND: {"model": Error}}
_CONFLICT = {**_NOT_FOUND, status.HTTP_409_CONFLICT: {"model": Error}}


def _no_content() -> Response:
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "", response_model=GroupList, operation_id="listGroups", summary="Мои группы", responses=_ACCESS
)
@inject
async def list_groups(
    service: FromDishka[GroupService], user: db.User = Depends(current_user)
) -> GroupList:
    """Группы, где состоит пользователь, по названию."""
    return GroupList(items=[Group.from_row(row) for row in await service.list_mine(user)])


@router.post(
    "",
    response_model=Group,
    status_code=status.HTTP_201_CREATED,
    operation_id="createGroup",
    summary="Создать группу (вы — владелец)",
    responses={**_ACCESS, status.HTTP_409_CONFLICT: {"model": Error}},
)
@inject
async def create_group(
    body: GroupCreate, service: FromDishka[GroupService], user: db.User = Depends(current_user)
) -> Group:
    """Не больше 5 групп на человека (409)."""
    return Group.from_row(await service.create(user, body.name, body.description))


@router.get(
    "/{group_id}",
    response_model=GroupDetail,
    operation_id="getGroup",
    summary="Группа с участниками",
    responses=_NOT_FOUND,
)
@inject
async def get_group(
    group_id: UUID, service: FromDishka[GroupService], user: db.User = Depends(current_user)
) -> GroupDetail:
    """Чужая группа — 404."""
    group, members = await service.get(user, group_id)
    return GroupDetail.model_validate(
        {
            **Group.from_row(group).model_dump(),
            "members": [GroupMember.model_validate(m.model_dump()) for m in members],
        }
    )


@router.patch(
    "/{group_id}",
    response_model=Group,
    operation_id="updateGroup",
    summary="Переименовать, описание, уведомления (владелец)",
    responses=_NOT_FOUND,
)
@inject
async def update_group(
    group_id: UUID,
    body: GroupUpdate,
    service: FromDishka[GroupService],
    user: db.User = Depends(current_user),
) -> Group:
    """Поля, которых нет в теле, не меняются."""
    row = await service.update(user, group_id, body.name, body.description, body.notify_publish)
    return Group.from_row(row)


@router.post(
    "/{group_id}/delete",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="deleteGroup",
    summary="Удалить группу (владелец, ввод названия)",
    responses={**_CONFLICT, status.HTTP_422_UNPROCESSABLE_ENTITY: {"model": Error}},
)
@inject
async def delete_group(
    group_id: UUID,
    body: GroupDelete,
    service: FromDishka[GroupService],
    user: db.User = Depends(current_user),
) -> Response:
    """Без включённых автоматизаций (409). Схемы — в архив; история и подключения удаляются."""
    await service.delete(user, group_id, body.name)
    return _no_content()


@router.patch(
    "/{group_id}/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="setMemberRole",
    summary="Сменить роль участника (владелец)",
    responses=_CONFLICT,
)
@inject
async def set_member_role(
    group_id: UUID,
    user_id: UUID,
    body: MemberRoleUpdate,
    service: FromDishka[GroupService],
    user: db.User = Depends(current_user),
) -> Response:
    """Владельца так не назначить — только передачей владения."""
    await service.set_role(user, group_id, user_id, GroupRole(body.role))
    return _no_content()


@router.delete(
    "/{group_id}/members/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="removeMember",
    summary="Исключить участника (владелец) или выйти (свой id)",
    responses=_CONFLICT,
)
@inject
async def remove_member(
    group_id: UUID,
    user_id: UUID,
    service: FromDishka[GroupService],
    user: db.User = Depends(current_user),
) -> Response:
    """Владелец выйти не может, пока не передаст владение (409). Автоматизации остаются в группе."""
    await service.remove_member(user, group_id, user_id)
    return _no_content()


@router.get(
    "/{group_id}/members/{user_id}/avatar",
    response_class=Response,
    operation_id="getMemberAvatar",
    summary="Фото профиля участника группы",
    responses={status.HTTP_200_OK: {"content": {"image/jpeg": {}}}, **_NOT_FOUND},
)
@inject
async def get_member_avatar(
    group_id: UUID,
    user_id: UUID,
    service: FromDishka[GroupService],
    avatars: FromDishka[AvatarService],
    user: db.User = Depends(current_user),
) -> Response:
    """Только участникам этой группы. 404 — фото нет."""
    _, members = await service.get(user, group_id)
    member = next((m for m in members if m.user_id == user_id), None)
    avatar = await avatars.get(member.telegram_id) if member else None
    if avatar is None:
        raise NotFoundError("Фото профиля нет.")
    return Response(
        content=avatar.content,
        media_type=avatar.content_type,
        headers={"Cache-Control": f"private, max-age={AvatarService.TTL}"},
    )


@router.get(
    "/{group_id}/invites",
    response_model=list[GroupInvite],
    operation_id="listInvites",
    summary="Действующие приглашения (владелец)",
    responses=_NOT_FOUND,
)
@inject
async def list_invites(
    group_id: UUID, service: FromDishka[GroupService], user: db.User = Depends(current_user)
) -> list[GroupInvite]:
    """Не отозванные, не истёкшие, не исчерпанные; токенов здесь нет."""
    return [
        GroupInvite.model_validate(i.model_dump()) for i in await service.invites(user, group_id)
    ]


@router.post(
    "/{group_id}/invites",
    response_model=GroupInviteCreated,
    status_code=status.HTTP_201_CREATED,
    operation_id="createInvite",
    summary="Новая ссылка-приглашение (владелец)",
    responses=_CONFLICT,
)
@inject
async def create_invite(
    group_id: UUID,
    body: GroupInviteCreate,
    service: FromDishka[GroupService],
    user: db.User = Depends(current_user),
) -> GroupInviteCreated:
    """Действует 7 дней или до отзыва. Токен показывается один раз."""
    invite, token = await service.create_invite(user, group_id, GroupRole(body.role), body.max_uses)
    return GroupInviteCreated.model_validate({**invite.model_dump(), "token": token})


@router.delete(
    "/{group_id}/invites/{invite_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="revokeInvite",
    summary="Отозвать приглашение (владелец)",
    responses=_NOT_FOUND,
)
@inject
async def revoke_invite(
    group_id: UUID,
    invite_id: UUID,
    service: FromDishka[GroupService],
    user: db.User = Depends(current_user),
) -> Response:
    """Ссылка перестаёт работать сразу."""
    await service.revoke_invite(user, group_id, invite_id)
    return _no_content()


@router.post(
    "/{group_id}/transfer",
    response_model=Group,
    operation_id="offerOwnership",
    summary="Предложить владение участнику (владелец)",
    responses=_CONFLICT,
)
@inject
async def offer_ownership(
    group_id: UUID,
    body: OwnerOffer,
    service: FromDishka[GroupService],
    user: db.User = Depends(current_user),
) -> Group:
    """Новый владелец подтверждает сам (`/transfer/accept`); user_id: null — отменить."""
    return Group.from_row(await service.offer_owner(user, group_id, body.user_id))


@router.post(
    "/{group_id}/transfer/accept",
    response_model=Group,
    operation_id="acceptOwnership",
    summary="Принять владение группой",
    responses=_NOT_FOUND,
)
@inject
async def accept_ownership(
    group_id: UUID, service: FromDishka[GroupService], user: db.User = Depends(current_user)
) -> Group:
    """Вместе с владением переходят подключения группы; прежний владелец становится редактором."""
    return Group.from_row(await service.accept_owner(user, group_id))


@invites_router.get(
    "/{token}",
    response_model=InvitePreview,
    operation_id="previewInvite",
    summary="Куда приглашает ссылка",
    responses=_NOT_FOUND,
)
@inject
async def preview_invite(
    token: str, service: FromDishka[GroupService], _: db.User = Depends(current_user)
) -> InvitePreview:
    """Только одобренным пользователям."""
    return InvitePreview.model_validate((await service.preview_invite(token)).model_dump())


@invites_router.post(
    "/{token}/accept",
    response_model=Group,
    operation_id="acceptInvite",
    summary="Вступить в группу по ссылке",
    responses=_CONFLICT,
)
@inject
async def accept_invite(
    token: str, service: FromDishka[GroupService], user: db.User = Depends(current_user)
) -> Group:
    """Владельцу придёт сообщение в бот входа. Ссылка недействительна или лимиты — 409."""
    return Group.from_row(await service.accept_invite(user, token))


@router.post(
    "/{group_id}/credential-requests",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="requestCredential",
    summary="Попросить владельца добавить подключение",
    responses=_NOT_FOUND,
)
@inject
async def request_credential(
    group_id: UUID,
    body: CredentialRequest,
    service: FromDishka[GroupService],
    user: db.User = Depends(current_user),
) -> Response:
    """Владельцу придёт сообщение в бот входа со ссылкой на мастер подключения."""
    await service.ask_credential(user, group_id, body.type, body.comment)
    return _no_content()


@router.get(
    "/{group_id}/audit",
    response_model=AuditPage,
    operation_id="listGroupAudit",
    summary="Журнал группы (владелец и администратор)",
    responses=_NOT_FOUND,
)
@inject
async def list_group_audit(
    group_id: UUID,
    service: FromDishka[GroupService],
    user: db.User = Depends(current_user),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
) -> AuditPage:
    """Новые первыми. Значений секретов в журнале нет."""
    rows, total = await service.audit(user, group_id, limit, offset)
    return AuditPage(
        items=[AuditEntry.model_validate(r.model_dump()) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post(
    "/{group_id}/appoint-owner",
    response_model=Group,
    operation_id="appointOwner",
    summary="Назначить владельца вместо заблокированного (администратор)",
    responses=_CONFLICT,
)
@inject
async def appoint_owner(
    group_id: UUID,
    body: OwnerOffer,
    service: FromDishka[GroupService],
    admin: db.User = Depends(require_admin),
) -> Group:
    """Только если владельца заблокировали (409). Подключения прежнего владельца удаляются."""
    if body.user_id is None:
        raise NotFoundError("Укажите участника.")
    return Group.from_row(await service.force_owner(admin, group_id, body.user_id))
