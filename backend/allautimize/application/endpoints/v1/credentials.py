"""Ручки подключений: типы, список, создание, удаление, проверка. Секреты не отдаются."""

from uuid import UUID

from dishka.integrations.fastapi import FromDishka, inject
from fastapi import APIRouter, Depends, Query, Response, status

from allautimize.application.endpoints.v1.dependencies import current_user, verify_origin
from allautimize.application.models.api.common import Error
from allautimize.application.models.api.credentials import (
    Credential,
    CredentialCreate,
    CredentialInfo,
    CredentialOption,
    CredentialOptions,
    CredentialOptionsRequest,
    CredentialTestResult,
    CredentialTransfer,
    CredentialType,
    CredentialUsage,
    SheetCheckRequest,
    SheetCheckResult,
    TelegramAccountCode,
    TelegramAccountPassword,
    TelegramAccountStart,
    TelegramAccountStep,
)
from allautimize.application.models.db import users as db
from allautimize.application.services.credentials import CredentialService
from allautimize.application.services.telegram_login import LoginStep, TelegramLoginService
from allautimize.core.models.base.request_id_route import RequestIDRoute

__all__ = ["router"]

router = APIRouter(
    prefix="/api/v1",
    tags=["Credentials"],
    route_class=RequestIDRoute,
    dependencies=[Depends(verify_origin)],
)

_ACCESS = {
    status.HTTP_401_UNAUTHORIZED: {"model": Error},
    status.HTTP_403_FORBIDDEN: {"model": Error},
}
_NOT_FOUND = {**_ACCESS, status.HTTP_404_NOT_FOUND: {"model": Error}}


@router.get(
    "/credential-types",
    response_model=list[CredentialType],
    operation_id="listCredentialTypes",
    summary="Типы подключений и схемы их форм",
    responses=_ACCESS,
)
@inject
async def list_credential_types(
    service: FromDishka[CredentialService],
    _: db.User = Depends(current_user),
) -> list[CredentialType]:
    """Секретные поля помечены ``writeOnly``."""
    return [
        CredentialType(
            type=spec.type,
            title=spec.title,
            description=spec.description,
            data_schema=spec.data_schema(),
            login=spec.login,
        )
        for spec in service.list_types()
    ]


@router.get(
    "/credentials",
    response_model=list[Credential],
    operation_id="listCredentials",
    summary="Подключения пользователя (без секретов)",
    responses=_ACCESS,
)
@inject
async def list_credentials(
    service: FromDishka[CredentialService],
    user: db.User = Depends(current_user),
    type_: str | None = Query(
        default=None, alias="type", description="Фильтр по типу — для выпадающего списка блока"
    ),
    group_id: UUID | None = Query(
        default=None, description="Подключения группы; без него — личные"
    ),
    automation_id: UUID | None = Query(
        default=None, description="Подключения, которые может использовать эта автоматизация"
    ),
) -> list[Credential]:
    """Свежие сверху."""
    rows = await service.list_for_user(user, type_, group_id, automation_id)
    return [Credential.from_row(row) for row in rows]


@router.post(
    "/credentials",
    response_model=Credential,
    status_code=status.HTTP_201_CREATED,
    operation_id="createCredential",
    summary="Создать подключение",
    responses={
        **_ACCESS,
        status.HTTP_422_UNPROCESSABLE_ENTITY: {"model": Error},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": Error},
    },
)
@inject
async def create_credential(
    body: CredentialCreate,
    service: FromDishka[CredentialService],
    user: db.User = Depends(current_user),
) -> Credential:
    """Секрет проверяется во внешнем сервисе и сохраняется зашифрованным; назад не возвращается."""
    return Credential.from_row(
        await service.create(user, body.type, body.name, body.data, body.group_id)
    )


@router.post(
    "/credentials/{credential_id}/transfer",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="transferCredential",
    summary="Подарить подключение группе или человеку",
    responses={
        **_ACCESS,
        status.HTTP_404_NOT_FOUND: {"model": Error},
        status.HTTP_409_CONFLICT: {"model": Error},
        status.HTTP_422_UNPROCESSABLE_ENTITY: {"model": Error},
    },
)
@inject
async def transfer_credential(
    credential_id: UUID,
    body: CredentialTransfer,
    service: FromDishka[CredentialService],
    user: db.User = Depends(current_user),
) -> Response:
    """Без согласия получателя и без возврата. Мешают включённые автоматизации (409)."""
    await service.transfer(user, credential_id, body.group_id, body.username, body.automation_ids)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.delete(
    "/credentials/{credential_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="deleteCredential",
    summary="Удалить подключение",
    responses={**_NOT_FOUND, status.HTTP_409_CONFLICT: {"model": Error}},
)
@inject
async def delete_credential(
    credential_id: UUID,
    service: FromDishka[CredentialService],
    user: db.User = Depends(current_user),
) -> Response:
    """409, если подключение используется в схемах автоматизаций."""
    await service.delete(user, credential_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/credentials/{credential_id}/test",
    response_model=CredentialTestResult,
    operation_id="testCredential",
    summary="Проверить, что подключение работает",
    responses=_NOT_FOUND,
)
@inject
async def test_credential(
    credential_id: UUID,
    service: FromDishka[CredentialService],
    user: db.User = Depends(current_user),
) -> CredentialTestResult:
    """``ok: false`` с понятным текстом, если сервис не принял секрет или недоступен."""
    ok, message = await service.test(user, credential_id)
    return CredentialTestResult(ok=ok, message=message)


@router.get(
    "/credentials/{credential_id}/info",
    response_model=CredentialInfo,
    operation_id="getCredentialInfo",
    summary="Сведения о подключении (живая проверка)",
    responses=_NOT_FOUND,
)
@inject
async def get_credential_info(
    credential_id: UUID,
    service: FromDishka[CredentialService],
    user: db.User = Depends(current_user),
) -> CredentialInfo:
    """Сведения типа: бот, ключ Google, лимит OpenRouter. Секрет не отдаётся."""
    info = await service.info(user, credential_id)
    return CredentialInfo(
        type=info.type,
        checked_at=info.checked_at,
        check_ok=info.ok,
        check_message=info.message,
        details=info.details,
    )


@router.get(
    "/credentials/{credential_id}/usages",
    response_model=list[CredentialUsage],
    operation_id="listCredentialUsages",
    summary="Автоматизации, в которых используется подключение",
    responses=_NOT_FOUND,
)
@inject
async def list_credential_usages(
    credential_id: UUID,
    service: FromDishka[CredentialService],
    user: db.User = Depends(current_user),
) -> list[CredentialUsage]:
    """Те же, что считает ``used_in_automations``; сначала новые."""
    return [CredentialUsage.from_row(row) for row in await service.usages(user, credential_id)]


@router.post(
    "/credentials/{credential_id}/check-sheet",
    response_model=SheetCheckResult,
    operation_id="checkCredentialSheet",
    summary="Проверить доступ сервисного аккаунта к таблице",
    responses={**_NOT_FOUND, status.HTTP_422_UNPROCESSABLE_ENTITY: {"model": Error}},
)
@inject
async def check_credential_sheet(
    credential_id: UUID,
    body: SheetCheckRequest,
    service: FromDishka[CredentialService],
    user: db.User = Depends(current_user),
) -> SheetCheckResult:
    """``ok: false`` с понятным текстом: нет доступа, нет такой таблицы, не та ссылка."""
    ok, title, message = await service.check_sheet(user, credential_id, body.spreadsheet)
    return SheetCheckResult(ok=ok, title=title, message=message)


@router.post(
    "/credentials/{credential_id}/options",
    response_model=CredentialOptions,
    operation_id="getCredentialOptions",
    summary="Список сервиса для поля блока: воронки, стадии, базы, цели",
    responses=_NOT_FOUND,
)
@inject
async def get_credential_options(
    credential_id: UUID,
    body: CredentialOptionsRequest,
    service: FromDishka[CredentialService],
    user: db.User = Depends(current_user),
) -> CredentialOptions:
    """Сервис не ответил — пустой список и текст в ``error``: поле можно заполнить вручную."""
    found, error = await service.options(user, credential_id, body.kind, body.parent)
    return CredentialOptions(options=[CredentialOption(**o) for o in found], error=error)


def _login_step(step: LoginStep) -> TelegramAccountStep:
    return TelegramAccountStep(
        login_id=step.login_id,
        step=step.step,
        hint=step.hint,
        credential=Credential.from_row(step.credential) if step.credential else None,
    )


_LOGIN = {
    **_NOT_FOUND,
    status.HTTP_409_CONFLICT: {"model": Error},
    status.HTTP_422_UNPROCESSABLE_ENTITY: {"model": Error},
    status.HTTP_429_TOO_MANY_REQUESTS: {"model": Error},
    status.HTTP_503_SERVICE_UNAVAILABLE: {"model": Error},
}


@router.post(
    "/credentials/telegram-account/login",
    response_model=TelegramAccountStep,
    operation_id="startTelegramAccountLogin",
    summary="Подключить аккаунт Telegram: отправить код",
    responses=_LOGIN,
)
@inject
async def start_telegram_account_login(
    body: TelegramAccountStart,
    service: FromDishka[TelegramLoginService],
    user: db.User = Depends(current_user),
) -> TelegramAccountStep:
    """Telegram присылает код в приложение (или SMS); вход живёт 10 минут."""
    step = await service.start(
        user, body.name.strip(), body.api_id, body.api_hash, body.phone, body.group_id
    )
    return _login_step(step)


@router.post(
    "/credentials/telegram-account/login/{login_id}/code",
    response_model=TelegramAccountStep,
    operation_id="sendTelegramAccountCode",
    summary="Подключить аккаунт Telegram: код",
    responses=_LOGIN,
)
@inject
async def send_telegram_account_code(
    login_id: str,
    body: TelegramAccountCode,
    service: FromDishka[TelegramLoginService],
    user: db.User = Depends(current_user),
) -> TelegramAccountStep:
    """``password`` — у аккаунта двухэтапная проверка; ``done`` — подключение сохранено."""
    return _login_step(await service.code(user, login_id, body.code))


@router.post(
    "/credentials/telegram-account/login/{login_id}/password",
    response_model=TelegramAccountStep,
    operation_id="sendTelegramAccountPassword",
    summary="Подключить аккаунт Telegram: пароль двухэтапной проверки",
    responses=_LOGIN,
)
@inject
async def send_telegram_account_password(
    login_id: str,
    body: TelegramAccountPassword,
    service: FromDishka[TelegramLoginService],
    user: db.User = Depends(current_user),
) -> TelegramAccountStep:
    """Пароль не сохраняется: им один раз подтверждается вход."""
    return _login_step(await service.password(user, login_id, body.password))


@router.delete(
    "/credentials/telegram-account/login/{login_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    operation_id="cancelTelegramAccountLogin",
    summary="Отменить вход в аккаунт Telegram",
    responses=_ACCESS,
)
@inject
async def cancel_telegram_account_login(
    login_id: str,
    service: FromDishka[TelegramLoginService],
    user: db.User = Depends(current_user),
) -> Response:
    """Код больше не примется."""
    await service.cancel(user, login_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
