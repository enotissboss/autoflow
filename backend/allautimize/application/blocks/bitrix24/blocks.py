"""Bitrix24 blocks: leads, deals, contacts, comments and tasks of the CRM."""

from typing import Any, ClassVar
from uuid import UUID

from pydantic import Field

from allautimize.application.blocks.base import (
    BlockOutput,
    BlockResult,
    BlockSettings,
    FatalError,
    HttpClient,
    Port,
    choice_field,
    credential_field,
    template_field,
)
from allautimize.application.blocks.bitrix24.api import call, portal_of
from allautimize.application.blocks.credential_kinds import BITRIX24_CREDENTIAL
from allautimize.application.blocks.http.service import (
    FieldValue,
    ServiceBlock,
    options_field,
    plain,
    to_number,
)

__all__ = [
    "BitrixCreateLead",
    "BitrixCreateDeal",
    "BitrixFindContact",
    "BitrixUpdateDealStage",
    "BitrixAddComment",
    "BitrixCreateTask",
]

FOUND_PORT = "found"
NOT_FOUND_PORT = "not_found"
_ENTITIES = {"deal": "Сделка", "lead": "Лид", "contact": "Контакт"}
_FIND_BY = {"PHONE": "Телефон", "EMAIL": "Email"}


class _Settings(BlockSettings):
    credential_id: UUID = credential_field("Bitrix24")


class _RecordOutput(BlockOutput):
    id: int = Field(title="ID записи")
    url: str = Field(default="", title="Ссылка на запись")


def _id(value: Any, field: str) -> int:
    """Id of a record.

    Raises:
        FatalError: Not a number.
    """
    try:
        return int(str(value).strip())
    except ValueError as error:
        raise FatalError(f"«{field}»: «{str(value)[:40]}» — не ID записи") from error


def _extra(fields: list[FieldValue]) -> dict[str, Any]:
    return {f.name: f.value for f in fields if f.name}


def _contacts(phone: str, email: str) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if phone.strip():
        out["PHONE"] = [{"VALUE": phone.strip(), "VALUE_TYPE": "WORK"}]
    if email.strip():
        out["EMAIL"] = [{"VALUE": email.strip(), "VALUE_TYPE": "WORK"}]
    return out


class LeadSettings(_Settings):
    """Settings of ``bitrix24.create_lead``."""

    title: str = template_field("Название лида", min_length=1, examples=["Заявка из Telegram"])
    name: str = template_field("Имя", default="")
    last_name: str = template_field("Фамилия", default="")
    phone: str = template_field("Телефон", default="")
    email: str = template_field("Email", default="")
    comments: str = template_field("Комментарий", default="")
    fields: list[FieldValue] = Field(
        default_factory=list, max_length=30, title="Другие поля (код поля — значение)"
    )


class BitrixCreateLead(ServiceBlock[LeadSettings, _RecordOutput]):
    """Creates a lead in the CRM of Bitrix24."""

    type: ClassVar[str] = "bitrix24.create_lead"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"last_name", "comments", "fields"})
    title: ClassVar[str] = "Bitrix24: создать лид"
    description: ClassVar[str] = "Создаёт лид с именем, телефоном, email и комментарием."
    credential_type: ClassVar[str | None] = BITRIX24_CREDENTIAL
    Settings = LeadSettings
    Output = _RecordOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"url"})

    async def call(
        self, http: HttpClient, data: dict[str, Any], settings: LeadSettings
    ) -> BlockResult[_RecordOutput]:
        """``crm.lead.add``."""
        fields = {
            "TITLE": settings.title,
            "NAME": settings.name,
            "LAST_NAME": settings.last_name,
            "COMMENTS": settings.comments,
            **_contacts(settings.phone, settings.email),
            **_extra(settings.fields),
        }
        lead_id = _id(await call(http, data, "crm.lead.add", {"fields": fields}), "ID")
        url = f"https://{portal_of(data)}/crm/lead/details/{lead_id}/"
        return BlockResult(_RecordOutput(id=lead_id, url=url))


class DealSettings(_Settings):
    """Settings of ``bitrix24.create_deal``."""

    title: str = template_field("Название сделки", min_length=1)
    category_id: str = options_field("Воронка", "bitrix24.categories", default="0")
    stage_id: str = options_field("Стадия", "bitrix24.stages", parent="category_id", default="")
    opportunity: str = template_field("Сумма", default="")
    contact_id: str = template_field("ID контакта", default="", examples=["{{ n2.contact_id }}"])
    comments: str = template_field("Комментарий", default="")
    fields: list[FieldValue] = Field(
        default_factory=list, max_length=30, title="Другие поля (код поля — значение)"
    )


class BitrixCreateDeal(ServiceBlock[DealSettings, _RecordOutput]):
    """Creates a deal in a pipeline of Bitrix24."""

    type: ClassVar[str] = "bitrix24.create_deal"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset(
        {
            "opportunity",
            "contact_id",
            "comments",
            "fields",
        }
    )
    title: ClassVar[str] = "Bitrix24: создать сделку"
    description: ClassVar[str] = "Создаёт сделку в нужной воронке и стадии, с суммой и контактом."
    credential_type: ClassVar[str | None] = BITRIX24_CREDENTIAL
    Settings = DealSettings
    Output = _RecordOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"url"})

    async def call(
        self, http: HttpClient, data: dict[str, Any], settings: DealSettings
    ) -> BlockResult[_RecordOutput]:
        """``crm.deal.add``."""
        fields: dict[str, Any] = {
            "TITLE": settings.title,
            "CATEGORY_ID": int(settings.category_id or 0),
            "COMMENTS": settings.comments,
        }
        if settings.stage_id.strip():
            fields["STAGE_ID"] = settings.stage_id.strip()
        amount = to_number(settings.opportunity, "Сумма")
        if amount is not None:
            fields["OPPORTUNITY"] = amount
        if str(settings.contact_id).strip():
            fields["CONTACT_ID"] = _id(settings.contact_id, "ID контакта")
        fields.update(_extra(settings.fields))
        deal_id = _id(await call(http, data, "crm.deal.add", {"fields": fields}), "ID")
        url = f"https://{portal_of(data)}/crm/deal/details/{deal_id}/"
        return BlockResult(_RecordOutput(id=deal_id, url=url))


class FindContactSettings(_Settings):
    """Settings of ``bitrix24.find_contact``."""

    by: str = choice_field("Искать по", _FIND_BY, "PHONE")
    value: str = template_field("Что искать", min_length=1, examples=["+79991234567"])


class FindContactOutput(BlockOutput):
    """Output of ``bitrix24.find_contact``."""

    found: bool = Field(title="Контакт найден")
    contact_id: int = Field(default=0, title="ID контакта")
    name: str = Field(default="", title="Имя")
    last_name: str = Field(default="", title="Фамилия")
    url: str = Field(default="", title="Ссылка на контакт")


class BitrixFindContact(ServiceBlock[FindContactSettings, FindContactOutput]):
    """Finds a contact of the CRM by a phone or an email."""

    type: ClassVar[str] = "bitrix24.find_contact"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Bitrix24: найти контакт"
    description: ClassVar[str] = "Ищет контакт по телефону или email: «Найден» и «Не найден»."
    credential_type: ClassVar[str | None] = BITRIX24_CREDENTIAL
    ports: ClassVar[tuple[Port, ...]] = (
        Port(FOUND_PORT, "Найден"),
        Port(NOT_FOUND_PORT, "Не найден"),
    )
    Settings = FindContactSettings
    Output = FindContactOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"url"})

    async def call(
        self, http: HttpClient, data: dict[str, Any], settings: FindContactSettings
    ) -> BlockResult[FindContactOutput]:
        """``crm.duplicate.findbycomm`` and ``crm.contact.get``."""
        result = await call(
            http,
            data,
            "crm.duplicate.findbycomm",
            {"entity_type": "CONTACT", "type": settings.by, "values": [settings.value.strip()]},
        )
        ids = result.get("CONTACT", []) if isinstance(result, dict) else []
        if not ids:
            return BlockResult(FindContactOutput(found=False), NOT_FOUND_PORT)
        contact_id = int(ids[0])
        contact = await call(http, data, "crm.contact.get", {"id": contact_id}) or {}
        return BlockResult(
            FindContactOutput(
                found=True,
                contact_id=contact_id,
                name=plain(contact.get("NAME")),
                last_name=plain(contact.get("LAST_NAME")),
                url=f"https://{portal_of(data)}/crm/contact/details/{contact_id}/",
            ),
            FOUND_PORT,
        )


class StageSettings(_Settings):
    """Settings of ``bitrix24.update_deal_stage``."""

    deal_id: str = template_field("ID сделки", min_length=1, examples=["{{ n2.id }}"])
    category_id: str = options_field("Воронка", "bitrix24.categories", default="0")
    stage_id: str = options_field("Новая стадия", "bitrix24.stages", parent="category_id")


class BitrixUpdateDealStage(ServiceBlock[StageSettings, _RecordOutput]):
    """Moves a deal to another stage."""

    type: ClassVar[str] = "bitrix24.update_deal_stage"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Bitrix24: сменить стадию сделки"
    description: ClassVar[str] = "Переводит сделку на выбранную стадию воронки."
    credential_type: ClassVar[str | None] = BITRIX24_CREDENTIAL
    Settings = StageSettings
    Output = _RecordOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"url"})

    async def call(
        self, http: HttpClient, data: dict[str, Any], settings: StageSettings
    ) -> BlockResult[_RecordOutput]:
        """``crm.deal.update``."""
        deal_id = _id(settings.deal_id, "ID сделки")
        await call(
            http,
            data,
            "crm.deal.update",
            {"id": deal_id, "fields": {"STAGE_ID": settings.stage_id}},
        )
        url = f"https://{portal_of(data)}/crm/deal/details/{deal_id}/"
        return BlockResult(_RecordOutput(id=deal_id, url=url))


class CommentSettings(_Settings):
    """Settings of ``bitrix24.add_comment``."""

    entity: str = choice_field("Куда", _ENTITIES, "deal")
    entity_id: str = template_field("ID записи", min_length=1, examples=["{{ n2.id }}"])
    text: str = template_field("Комментарий", min_length=1, max_length=10_000)


class BitrixAddComment(ServiceBlock[CommentSettings, _RecordOutput]):
    """Adds a comment to the timeline of a deal, a lead or a contact."""

    type: ClassVar[str] = "bitrix24.add_comment"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Bitrix24: комментарий в карточку"
    description: ClassVar[str] = "Пишет комментарий в ленту сделки, лида или контакта."
    credential_type: ClassVar[str | None] = BITRIX24_CREDENTIAL
    Settings = CommentSettings
    Output = _RecordOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"url"})

    async def call(
        self, http: HttpClient, data: dict[str, Any], settings: CommentSettings
    ) -> BlockResult[_RecordOutput]:
        """``crm.timeline.comment.add``."""
        fields = {
            "ENTITY_ID": _id(settings.entity_id, "ID записи"),
            "ENTITY_TYPE": settings.entity,
            "COMMENT": settings.text,
        }
        comment_id = _id(
            await call(http, data, "crm.timeline.comment.add", {"fields": fields}), "ID"
        )
        return BlockResult(_RecordOutput(id=comment_id))


class TaskSettings(_Settings):
    """Settings of ``bitrix24.create_task``."""

    title: str = template_field("Задача", min_length=1)
    description: str = template_field("Описание", default="")
    responsible_id: str = options_field("Ответственный", "bitrix24.users")
    deadline: str = template_field(
        "Крайний срок",
        default="",
        examples=["2026-11-01T18:00"],
        description="Дата и время, пусто — без срока",
    )


class BitrixCreateTask(ServiceBlock[TaskSettings, _RecordOutput]):
    """Creates a task for a user of the portal."""

    type: ClassVar[str] = "bitrix24.create_task"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"description", "deadline"})
    title: ClassVar[str] = "Bitrix24: создать задачу"
    description: ClassVar[str] = "Ставит задачу сотруднику со сроком и описанием."
    credential_type: ClassVar[str | None] = BITRIX24_CREDENTIAL
    Settings = TaskSettings
    Output = _RecordOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"url"})

    async def call(
        self, http: HttpClient, data: dict[str, Any], settings: TaskSettings
    ) -> BlockResult[_RecordOutput]:
        """``tasks.task.add``."""
        fields: dict[str, Any] = {
            "TITLE": settings.title,
            "DESCRIPTION": settings.description,
            "RESPONSIBLE_ID": _id(settings.responsible_id, "Ответственный"),
        }
        if settings.deadline.strip():
            fields["DEADLINE"] = settings.deadline.strip()
        result = await call(http, data, "tasks.task.add", {"fields": fields}) or {}
        task = result.get("task", {}) if isinstance(result, dict) else {}
        task_id = _id(task.get("id", 0), "ID задачи")
        url = f"https://{portal_of(data)}/company/personal/user/0/tasks/task/view/{task_id}/"
        return BlockResult(_RecordOutput(id=task_id, url=url))
