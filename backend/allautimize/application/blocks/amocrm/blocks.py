"""amoCRM blocks: a deal with a contact, contacts, stages, notes and tasks."""

import time
from typing import Any, ClassVar
from uuid import UUID

from pydantic import Field

from allautimize.application.blocks.amocrm.api import call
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
from allautimize.application.blocks.credential_kinds import AMOCRM_CREDENTIAL
from allautimize.application.blocks.http.service import ServiceBlock, options_field, to_number

__all__ = [
    "AmoCreateLead",
    "AmoFindContact",
    "AmoUpdateLeadStatus",
    "AmoAddNote",
    "AmoCreateTask",
]

FOUND_PORT = "found"
NOT_FOUND_PORT = "not_found"
_ENTITIES = {"leads": "Сделка", "contacts": "Контакт"}


class _Settings(BlockSettings):
    credential_id: UUID = credential_field("amoCRM")


def _id(value: Any, field: str) -> int:
    """Id of a record.

    Raises:
        FatalError: Not a number.
    """
    try:
        return int(str(value).strip())
    except ValueError as error:
        raise FatalError(f"«{field}»: «{str(value)[:40]}» — не ID") from error


class LeadOutput(BlockOutput):
    """Output of ``amocrm.create_lead``."""

    lead_id: int = Field(title="ID сделки")
    contact_id: int = Field(default=0, title="ID контакта")
    url: str = Field(default="", title="Ссылка на сделку")


class CreateLeadSettings(_Settings):
    """Settings of ``amocrm.create_lead``."""

    name: str = template_field("Название сделки", min_length=1, examples=["Заявка из Telegram"])
    price: str = template_field("Бюджет", default="")
    pipeline_id: str = options_field("Воронка", "amocrm.pipelines", default="")
    status_id: str = options_field("Этап", "amocrm.statuses", parent="pipeline_id", default="")
    contact_name: str = template_field("Имя контакта", default="")
    phone: str = template_field("Телефон", default="")
    email: str = template_field("Email", default="")
    note: str = template_field("Примечание", default="")


class AmoCreateLead(ServiceBlock[CreateLeadSettings, LeadOutput]):
    """Creates a deal with a contact in amoCRM."""

    type: ClassVar[str] = "amocrm.create_lead"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset(
        {
            "price",
            "contact_name",
            "phone",
            "email",
            "note",
        }
    )
    title: ClassVar[str] = "amoCRM: создать сделку"
    description: ClassVar[str] = "Создаёт сделку в нужной воронке и этапе вместе с контактом."
    credential_type: ClassVar[str | None] = AMOCRM_CREDENTIAL
    Settings = CreateLeadSettings
    Output = LeadOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"url"})

    async def call(
        self, http: HttpClient, data: dict[str, Any], settings: CreateLeadSettings
    ) -> BlockResult[LeadOutput]:
        """``POST /leads/complex``, then a note if there is one."""
        lead: dict[str, Any] = {"name": settings.name}
        price = to_number(settings.price, "Бюджет")
        if price is not None:
            lead["price"] = int(price)
        if settings.pipeline_id.strip():
            lead["pipeline_id"] = _id(settings.pipeline_id, "Воронка")
        if settings.status_id.strip():
            lead["status_id"] = _id(settings.status_id, "Этап")
        custom = []
        if settings.phone.strip():
            custom.append(
                {
                    "field_code": "PHONE",
                    "values": [{"value": settings.phone.strip(), "enum_code": "WORK"}],
                }
            )
        if settings.email.strip():
            custom.append(
                {
                    "field_code": "EMAIL",
                    "values": [{"value": settings.email.strip(), "enum_code": "WORK"}],
                }
            )
        if settings.contact_name.strip() or custom:
            contact: dict[str, Any] = {
                "name": settings.contact_name.strip() or settings.phone.strip()
            }
            if custom:
                contact["custom_fields_values"] = custom
            lead["_embedded"] = {"contacts": [contact]}
        created = await call(http, data, "POST", "/leads/complex", [lead]) or [{}]
        first = created[0] if isinstance(created, list) and created else {}
        lead_id = _id(first.get("id", 0), "ID сделки")
        if settings.note.strip():
            await call(
                http,
                data,
                "POST",
                f"/leads/{lead_id}/notes",
                [{"note_type": "common", "params": {"text": settings.note}}],
            )
        return BlockResult(
            LeadOutput(
                lead_id=lead_id,
                contact_id=int(first.get("contact_id") or 0),
                url=f"{data['account']}/leads/detail/{lead_id}",
            )
        )


class FindContactSettings(_Settings):
    """Settings of ``amocrm.find_contact``."""

    query: str = template_field(
        "Что искать", min_length=1, description="Телефон, email или имя", examples=["+79991234567"]
    )


class FindContactOutput(BlockOutput):
    """Output of ``amocrm.find_contact``."""

    found: bool = Field(title="Контакт найден")
    contact_id: int = Field(default=0, title="ID контакта")
    name: str = Field(default="", title="Имя")
    lead_ids: list[int] = Field(default_factory=list, title="ID сделок контакта")


class AmoFindContact(ServiceBlock[FindContactSettings, FindContactOutput]):
    """Finds a contact by a phone, an email or a name."""

    type: ClassVar[str] = "amocrm.find_contact"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "amoCRM: найти контакт"
    description: ClassVar[str] = (
        "Ищет контакт по телефону, email или имени: «Найден» и «Не найден»."
    )
    credential_type: ClassVar[str | None] = AMOCRM_CREDENTIAL
    ports: ClassVar[tuple[Port, ...]] = (
        Port(FOUND_PORT, "Найден"),
        Port(NOT_FOUND_PORT, "Не найден"),
    )
    Settings = FindContactSettings
    Output = FindContactOutput

    async def call(
        self, http: HttpClient, data: dict[str, Any], settings: FindContactSettings
    ) -> BlockResult[FindContactOutput]:
        """``GET /contacts?query=…&with=leads``."""
        found = await call(
            http,
            data,
            "GET",
            "/contacts",
            params=[("query", settings.query.strip()), ("with", "leads"), ("limit", "1")],
        )
        contacts = ((found or {}).get("_embedded") or {}).get("contacts", [])
        if not contacts:
            return BlockResult(FindContactOutput(found=False), NOT_FOUND_PORT)
        contact = contacts[0]
        leads = (contact.get("_embedded") or {}).get("leads", [])
        return BlockResult(
            FindContactOutput(
                found=True,
                contact_id=int(contact.get("id", 0)),
                name=str(contact.get("name") or ""),
                lead_ids=[int(lead["id"]) for lead in leads if "id" in lead],
            ),
            FOUND_PORT,
        )


class StatusSettings(_Settings):
    """Settings of ``amocrm.update_lead_status``."""

    lead_id: str = template_field("ID сделки", min_length=1, examples=["{{ n2.lead_id }}"])
    pipeline_id: str = options_field("Воронка", "amocrm.pipelines", min_length=1)
    status_id: str = options_field(
        "Новый этап", "amocrm.statuses", parent="pipeline_id", min_length=1
    )


class AmoUpdateLeadStatus(ServiceBlock[StatusSettings, LeadOutput]):
    """Moves a deal to another stage."""

    type: ClassVar[str] = "amocrm.update_lead_status"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "amoCRM: сменить этап сделки"
    description: ClassVar[str] = "Переводит сделку на выбранный этап воронки."
    credential_type: ClassVar[str | None] = AMOCRM_CREDENTIAL
    Settings = StatusSettings
    Output = LeadOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"url"})

    async def call(
        self, http: HttpClient, data: dict[str, Any], settings: StatusSettings
    ) -> BlockResult[LeadOutput]:
        """``PATCH /leads/{id}``."""
        lead_id = _id(settings.lead_id, "ID сделки")
        await call(
            http,
            data,
            "PATCH",
            f"/leads/{lead_id}",
            {
                "pipeline_id": _id(settings.pipeline_id, "Воронка"),
                "status_id": _id(settings.status_id, "Этап"),
            },
        )
        return BlockResult(
            LeadOutput(lead_id=lead_id, url=f"{data['account']}/leads/detail/{lead_id}")
        )


class NoteSettings(_Settings):
    """Settings of ``amocrm.add_note``."""

    entity: str = choice_field("Куда", _ENTITIES, "leads")
    entity_id: str = template_field("ID записи", min_length=1, examples=["{{ n2.lead_id }}"])
    text: str = template_field("Текст примечания", min_length=1, max_length=10_000)


class NoteOutput(BlockOutput):
    """Output of ``amocrm.add_note``."""

    note_id: int = Field(default=0, title="ID примечания")


class AmoAddNote(ServiceBlock[NoteSettings, NoteOutput]):
    """Adds a note to a deal or a contact."""

    type: ClassVar[str] = "amocrm.add_note"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "amoCRM: добавить примечание"
    description: ClassVar[str] = "Пишет примечание в карточку сделки или контакта."
    credential_type: ClassVar[str | None] = AMOCRM_CREDENTIAL
    Settings = NoteSettings
    Output = NoteOutput

    async def call(
        self, http: HttpClient, data: dict[str, Any], settings: NoteSettings
    ) -> BlockResult[NoteOutput]:
        """``POST /{entity}/{id}/notes``."""
        entity_id = _id(settings.entity_id, "ID записи")
        created = await call(
            http,
            data,
            "POST",
            f"/{settings.entity}/{entity_id}/notes",
            [{"note_type": "common", "params": {"text": settings.text}}],
        )
        notes = ((created or {}).get("_embedded") or {}).get("notes", [{}])
        return BlockResult(NoteOutput(note_id=int((notes or [{}])[0].get("id", 0))))


class TaskSettings(_Settings):
    """Settings of ``amocrm.create_task``."""

    entity: str = choice_field("К чему", _ENTITIES, "leads")
    entity_id: str = template_field("ID записи", min_length=1, examples=["{{ n2.lead_id }}"])
    text: str = template_field("Задача", min_length=1, max_length=5_000)
    hours: int = Field(default=24, ge=1, le=24 * 90, title="Срок, часов от запуска")
    responsible_id: str = options_field(
        "Ответственный (пусто — владелец сделки)", "amocrm.users", default=""
    )


class TaskOutput(BlockOutput):
    """Output of ``amocrm.create_task``."""

    task_id: int = Field(default=0, title="ID задачи")


class AmoCreateTask(ServiceBlock[TaskSettings, TaskOutput]):
    """Creates a task on a deal or a contact."""

    type: ClassVar[str] = "amocrm.create_task"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"hours", "responsible_id"})
    title: ClassVar[str] = "amoCRM: создать задачу"
    description: ClassVar[str] = "Ставит задачу по сделке или контакту со сроком."
    credential_type: ClassVar[str | None] = AMOCRM_CREDENTIAL
    Settings = TaskSettings
    Output = TaskOutput

    async def call(
        self, http: HttpClient, data: dict[str, Any], settings: TaskSettings
    ) -> BlockResult[TaskOutput]:
        """``POST /tasks``."""
        task: dict[str, Any] = {
            "text": settings.text,
            "complete_till": int(time.time()) + settings.hours * 3600,
            "entity_id": _id(settings.entity_id, "ID записи"),
            "entity_type": settings.entity,
        }
        if settings.responsible_id.strip():
            task["responsible_user_id"] = _id(settings.responsible_id, "Ответственный")
        created = await call(http, data, "POST", "/tasks", [task])
        tasks = ((created or {}).get("_embedded") or {}).get("tasks", [{}])
        return BlockResult(TaskOutput(task_id=int((tasks or [{}])[0].get("id", 0))))
