"""Jira blocks: find issues (by filters or JQL), comments of an issue, attachments of an issue."""

import re
from typing import Any, ClassVar
from uuid import UUID

from pydantic import BaseModel, Field, ValidationInfo, field_validator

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
from allautimize.application.blocks.credential_kinds import JIRA_CREDENTIAL
from allautimize.application.blocks.http.service import ServiceBlock
from allautimize.application.blocks.jira.api import (
    BASE_FIELDS,
    MAX_ISSUES,
    MAX_TEXT,
    attachment_row,
    base_url,
    call,
    issue_row,
    search,
    text_of,
)
from allautimize.application.blocks.jira.jql import (
    ASSIGNEES,
    CONDITION_OPERATORS,
    FIELD_ID,
    ORDERS,
    PERIODS,
    UNITS,
    build_jql,
)

__all__ = ["JiraSearch", "JiraSearchV2", "JiraComments", "JiraAttachments", "issue_key"]

FOUND_PORT = "found"
NOT_FOUND_PORT = "not_found"
#: re.Pattern: Key of an issue, in a link too: ``PSD-11033``.
_KEY = re.compile(r"\b([A-Z][A-Z0-9_]+-\d+)\b")
#: re.Pattern: Id of a field: ``customfield_10105``, ``duedate``.
_FIELD = re.compile(r"^[A-Za-z0-9_.]{1,60}$")
#: dict[str, str]: Which attachments → titles.
_KINDS = {
    "all": "Все",
    "images": "Картинки",
    "tables": "Таблицы и тексты (CSV, XLSX, TXT)",
}
_TABLES = (".csv", ".xlsx", ".txt", ".tsv")


def issue_key(value: str) -> str:
    """Key of an issue from the key or a link to it.

    Raises:
        FatalError: No key in the value.
    """
    found = _KEY.findall(value.strip().upper())
    if not found:
        raise FatalError(f"«{value[:60]}» — не ключ карточки Jira (вида PSD-123)")
    return str(found[-1])


class _Settings(BlockSettings):
    credential_id: UUID = credential_field("Jira")


class IssueSettings(_Settings):
    """An issue of a block."""

    issue: str = template_field(
        "Карточка",
        min_length=1,
        examples=["PSD-11033", "{{ n2.issues.0.key }}"],
        description="Ключ карточки или ссылка на неё",
    )


class SearchSettings(_Settings):
    """Settings of ``jira.search``."""

    jql: str = template_field(
        "Запрос JQL",
        min_length=1,
        max_length=4000,
        examples=['project = PSD AND status = "В работе" AND created >= -1d'],
        description="Как в поиске Jira (расширенный поиск)",
    )
    fields: list[str] = Field(
        default_factory=list,
        max_length=20,
        title="Ещё поля (необязательно)",
        examples=[["customfield_10105", "duedate"]],
        description="Id полей: в fields.<id> каждой карточки",
    )
    limit: int = Field(default=50, ge=1, le=MAX_ISSUES, title="Не больше карточек")

    @field_validator("fields")
    @classmethod
    def _fields(cls, value: list[str]) -> list[str]:
        fields = [v.strip() for v in value if v.strip()]
        for field in fields:
            if not _FIELD.match(field):
                raise ValueError(f"«{field[:40]}» — не id поля (customfield_10105, duedate…)")
        return fields


class SearchOutput(BlockOutput):
    """Output of ``jira.search``."""

    issues: list[dict[str, Any]] = Field(
        title="Карточки",
        description=(
            "key, url, summary, status, type, priority, assignee, reporter, created, updated, "
            "labels, description, attachments, images_count, fields"
        ),
    )
    count: int = Field(title="Сколько найдено")
    keys: list[str] = Field(default_factory=list, title="Ключи")


class JiraSearch(ServiceBlock[SearchSettings, SearchOutput]):
    """Finds issues by JQL."""

    type: ClassVar[str] = "jira.search"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"fields", "limit"})
    title: ClassVar[str] = "Jira: найти карточки"
    description: ClassVar[str] = (
        "Карточки Jira по запросу JQL: статус, исполнитель, описание, вложения, свои поля."
    )
    credential_type: ClassVar[str | None] = JIRA_CREDENTIAL
    ports: ClassVar[tuple[Port, ...]] = (
        Port(FOUND_PORT, "Найдены"),
        Port(NOT_FOUND_PORT, "Нет карточек"),
    )
    timeout: ClassVar[float] = 120.0
    Settings = SearchSettings
    Output = SearchOutput
    history_fields: ClassVar[frozenset[str]] = frozenset(
        {"keys", "issues[].key", "issues[].status", "issues[].images_count"}
    )

    async def call(
        self, http: HttpClient, data: dict[str, Any], settings: SearchSettings
    ) -> BlockResult[SearchOutput]:
        """Search, all pages up to the limit."""
        fields = list(dict.fromkeys(BASE_FIELDS + settings.fields))
        found = await search(http, data, settings.jql, fields, settings.limit)
        issues = [issue_row(i, base_url(data), settings.fields) for i in found]
        output = SearchOutput(issues=issues, count=len(issues), keys=[i["key"] for i in issues])
        return BlockResult(output, FOUND_PORT if issues else NOT_FOUND_PORT)


#: dict[str, str]: How «Найти карточки» v2 searches → title.
_MODES = {"builder": "Конструктор", "jql": "Свой JQL"}
#: dict[str, str]: Show a field only in the builder.
_BUILDER = {"mode": "builder"}


def _form_field(
    title: str,
    default: Any = None,
    *,
    choices: dict[str, str] | None = None,
    show: dict[str, str] | None = None,
    options: dict[str, str] | None = None,
    template: bool = False,
    **kwargs: Any,
) -> Any:
    """A field of the builder: a choice, a list of the service, shown only for some values.

    Args:
        title: Label of the field.
        default: Value by default (``None`` — ``default_factory`` from ``kwargs``).
        choices: Value → title: a select (like ``choice_field``).
        show: ``x-show-if``: the field is needed only when other fields have these values.
        options: ``x-options`` ``{kind, parent}``: the list comes from Jira.
        template: The field takes ``{{ }}`` templates.
        **kwargs: Other arguments of ``pydantic.Field``.
    """

    def extra(schema: dict[str, Any]) -> None:
        if choices is not None:
            schema.pop("enum", None)
            schema["oneOf"] = [{"const": value, "title": text} for value, text in choices.items()]
        if show is not None:
            schema["x-show-if"] = show
        if options is not None:
            schema["x-options"] = options
        if template:
            schema["x-template"] = True

    if default is not None:
        kwargs["default"] = default
    return Field(title=title, json_schema_extra=extra, **kwargs)


class JqlCondition(BaseModel):
    """An own condition of the builder: field, how, value."""

    field: str = Field(
        title="Поле",
        min_length=1,
        max_length=60,
        examples=["customfield_10105", "duedate"],
        description="Id поля Jira: customfield_10105, duedate, reporter…",
    )
    operator: str = _form_field("Условие", "eq", choices=CONDITION_OPERATORS)
    value: str = _form_field("Значение", "", template=True)

    @field_validator("field")
    @classmethod
    def _field(cls, value: str) -> str:
        value = value.strip()
        if not FIELD_ID.match(value):
            raise ValueError(f"«{value[:40]}» — не id поля (customfield_10105, duedate…)")
        return value

    @field_validator("operator")
    @classmethod
    def _operator(cls, value: str) -> str:
        if value not in CONDITION_OPERATORS:
            raise ValueError(f"Неизвестное условие «{value}»")
        return value


def _period_fields(prefix: str, title: str) -> dict[str, Any]:
    """Fields of a period: kind, «за последние N часов/дней», «с даты по дату»."""
    last = {**_BUILDER, prefix: "last"}
    dates = {**_BUILDER, prefix: "range"}
    return {
        prefix: _form_field(title, "any", choices=PERIODS, show=_BUILDER),
        "n": _form_field("Сколько", 1, show=last, ge=1, le=1000),
        "unit": _form_field("Чего", "d", choices=UNITS, show=last),
        "from": _form_field(
            "С даты (ГГГГ-ММ-ДД)", "", show=dates, template=True, examples=["2026-10-01"]
        ),
        "to": _form_field(
            "По дату (ГГГГ-ММ-ДД)", "", show=dates, template=True, examples=["2026-10-31"]
        ),
    }


_CREATED = _period_fields("created", "Создана")
_UPDATED = _period_fields("updated", "Изменена")


class SearchV2Settings(_Settings):
    """Settings of ``jira.search`` v2: filters of the builder or an own JQL."""

    mode: str = _form_field("Как искать", "builder", choices=_MODES)
    jql: str = _form_field(
        "Запрос JQL",
        "",
        show={"mode": "jql"},
        template=True,
        max_length=4000,
        examples=['project = PSD AND status = "В работе" AND created >= -1d'],
        description="Как в поиске Jira (расширенный поиск)",
        validate_default=True,
    )
    project: str = _form_field(
        "Проект",
        "",
        show=_BUILDER,
        options={"kind": "jira.projects"},
        template=True,
        max_length=100,
        validate_default=True,
    )
    statuses: list[str] = _form_field(
        "Статус (пусто — любой)",
        show=_BUILDER,
        options={"kind": "jira.statuses", "parent": "project"},
        default_factory=list,
        max_length=30,
    )
    created: str = _CREATED["created"]
    created_n: int = _CREATED["n"]
    created_unit: str = _CREATED["unit"]
    created_from: str = _CREATED["from"]
    created_to: str = _CREATED["to"]
    issue_types: list[str] = _form_field(
        "Тип задачи",
        show=_BUILDER,
        options={"kind": "jira.issuetypes", "parent": "project"},
        default_factory=list,
        max_length=20,
    )
    assignee: str = _form_field("Исполнитель", "any", choices=ASSIGNEES, show=_BUILDER)
    assignee_login: str = _form_field(
        "Логин или accountId исполнителя",
        "",
        show={**_BUILDER, "assignee": "login"},
        template=True,
        max_length=200,
    )
    labels: list[str] = _form_field(
        "Метки", show=_BUILDER, default_factory=list, max_length=20, examples=[["срочно"]]
    )
    priorities: list[str] = _form_field(
        "Приоритет",
        show=_BUILDER,
        options={"kind": "jira.priorities"},
        default_factory=list,
        max_length=10,
    )
    updated: str = _UPDATED["updated"]
    updated_n: int = _UPDATED["n"]
    updated_unit: str = _UPDATED["unit"]
    updated_from: str = _UPDATED["from"]
    updated_to: str = _UPDATED["to"]
    text: str = _form_field(
        "Текст содержит",
        "",
        show=_BUILDER,
        template=True,
        max_length=500,
        description="Поиск по названию, описанию и комментариям",
    )
    conditions: list[JqlCondition] = _form_field(
        "Свои условия", show=_BUILDER, default_factory=list, max_length=10
    )
    order: str = _form_field("Сортировка", "created DESC", choices=ORDERS, show=_BUILDER)
    fields: list[str] = Field(
        default_factory=list,
        max_length=20,
        title="Ещё поля карточки",
        examples=[["customfield_10105", "duedate"]],
        description="Id полей: в fields.<id> каждой карточки",
    )
    limit: int = Field(default=50, ge=1, le=MAX_ISSUES, title="Не больше карточек")

    @field_validator("mode", "created", "updated", "created_unit", "updated_unit", "assignee")
    @classmethod
    def _choice(cls, value: str, info: ValidationInfo) -> str:
        known = {
            "mode": _MODES,
            "created": PERIODS,
            "updated": PERIODS,
            "created_unit": UNITS,
            "updated_unit": UNITS,
            "assignee": ASSIGNEES,
        }[str(info.field_name)]
        if value not in known:
            raise ValueError(f"Неизвестное значение «{value}»")
        return value

    @field_validator("jql")
    @classmethod
    def _jql(cls, value: str, info: ValidationInfo) -> str:
        if info.data.get("mode") == "jql" and not value.strip():
            raise ValueError("Впишите запрос JQL")
        return value

    @field_validator("project")
    @classmethod
    def _project(cls, value: str, info: ValidationInfo) -> str:
        if info.data.get("mode", "builder") == "builder" and not value.strip():
            raise ValueError("Выберите проект")
        return value.strip()

    @field_validator("order")
    @classmethod
    def _order(cls, value: str) -> str:
        if value not in ORDERS:
            raise ValueError(f"Неизвестная сортировка «{value}»")
        return value

    @field_validator("fields")
    @classmethod
    def _fields(cls, value: list[str]) -> list[str]:
        fields = [v.strip() for v in value if v.strip()]
        for field in fields:
            if not _FIELD.match(field):
                raise ValueError(f"«{field[:40]}» — не id поля (customfield_10105, duedate…)")
        return fields

    def query(self) -> str:
        """The JQL of the search: own, or built from the filters.

        Raises:
            FatalError: A filter is wrong (a date not ГГГГ-ММ-ДД).
        """
        if self.mode == "jql":
            return self.jql
        try:
            return build_jql(self.model_dump())
        except ValueError as error:
            raise FatalError(f"Фильтр Jira: {error}") from error


class JiraSearchV2(ServiceBlock[SearchV2Settings, SearchOutput]):
    """Finds issues by the filters of the builder or by an own JQL."""

    type: ClassVar[str] = "jira.search"
    version: ClassVar[int] = 2
    advanced_fields: ClassVar[frozenset[str]] = frozenset(
        {
            "issue_types",
            "assignee",
            "labels",
            "priorities",
            "updated",
            "text",
            "conditions",
            "order",
            "fields",
            "limit",
        }
    )
    title: ClassVar[str] = "Jira: найти карточки"
    description: ClassVar[str] = (
        "Карточки Jira по фильтрам — проект, статус, когда создана, исполнитель, свои поля — "
        "или по своему запросу JQL."
    )
    credential_type: ClassVar[str | None] = JIRA_CREDENTIAL
    ports: ClassVar[tuple[Port, ...]] = JiraSearch.ports
    timeout: ClassVar[float] = 120.0
    Settings = SearchV2Settings
    Output = SearchOutput
    history_fields: ClassVar[frozenset[str]] = JiraSearch.history_fields

    async def call(
        self, http: HttpClient, data: dict[str, Any], settings: SearchV2Settings
    ) -> BlockResult[SearchOutput]:
        """Search by the query of the settings, all pages up to the limit."""
        fields = list(dict.fromkeys(BASE_FIELDS + settings.fields))
        found = await search(http, data, settings.query(), fields, settings.limit)
        issues = [issue_row(i, base_url(data), settings.fields) for i in found]
        output = SearchOutput(issues=issues, count=len(issues), keys=[i["key"] for i in issues])
        return BlockResult(output, FOUND_PORT if issues else NOT_FOUND_PORT)


class CommentsOutput(BlockOutput):
    """Output of ``jira.comments``."""

    comments: list[dict[str, Any]] = Field(title="Комментарии", description="author, text, created")
    text: str = Field(default="", title="Все комментарии текстом")
    last: str = Field(default="", title="Последний комментарий")
    count: int = Field(title="Сколько комментариев")


class JiraComments(ServiceBlock[IssueSettings, CommentsOutput]):
    """Comments of an issue, oldest first."""

    type: ClassVar[str] = "jira.comments"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Jira: комментарии карточки"
    description: ClassVar[str] = (
        "Комментарии карточки Jira: автор, текст, время — и всё одним текстом."
    )
    credential_type: ClassVar[str | None] = JIRA_CREDENTIAL
    Settings = IssueSettings
    Output = CommentsOutput

    async def call(
        self, http: HttpClient, data: dict[str, Any], settings: IssueSettings
    ) -> BlockResult[CommentsOutput]:
        """``GET /issue/{key}/comment``."""
        key = issue_key(settings.issue)
        found = await call(
            http, data, "GET", f"/rest/api/2/issue/{key}/comment", params=[("maxResults", "1000")]
        )
        comments = [
            {
                "author": str((c.get("author") or {}).get("displayName", "")),
                "text": text_of(c.get("body")).strip()[:MAX_TEXT],
                "created": str(c.get("created", "")),
            }
            for c in (found or {}).get("comments") or []
            if isinstance(c, dict)
        ]
        comments = [c for c in comments if c["text"]]
        return BlockResult(
            CommentsOutput(
                comments=comments,
                text="\n".join(c["text"] for c in comments)[:MAX_TEXT],
                last=comments[-1]["text"] if comments else "",
                count=len(comments),
            )
        )


class AttachmentsSettings(IssueSettings):
    """Settings of ``jira.attachments``."""

    kind: str = choice_field("Какие вложения", _KINDS, "all")


class AttachmentsOutput(BlockOutput):
    """Output of ``jira.attachments``."""

    attachments: list[dict[str, Any]] = Field(
        title="Вложения",
        description="id, filename, mime, size, url (для «Прочитать таблицу из файла»), is_image",
    )
    count: int = Field(title="Сколько вложений")


class JiraAttachments(ServiceBlock[AttachmentsSettings, AttachmentsOutput]):
    """Attachments of an issue: names, types and links to read them."""

    type: ClassVar[str] = "jira.attachments"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Jira: вложения карточки"
    description: ClassVar[str] = (
        "Вложения карточки Jira: файлы, картинки, таблицы — ссылки для чтения таблиц из файлов."
    )
    credential_type: ClassVar[str | None] = JIRA_CREDENTIAL
    ports: ClassVar[tuple[Port, ...]] = (
        Port(FOUND_PORT, "Есть вложения"),
        Port(NOT_FOUND_PORT, "Нет вложений"),
    )
    Settings = AttachmentsSettings
    Output = AttachmentsOutput
    history_fields: ClassVar[frozenset[str]] = frozenset(
        {"attachments[].mime", "attachments[].is_image"}
    )

    async def call(
        self, http: HttpClient, data: dict[str, Any], settings: AttachmentsSettings
    ) -> BlockResult[AttachmentsOutput]:
        """``GET /issue/{key}?fields=attachment``."""
        key = issue_key(settings.issue)
        found = await call(
            http, data, "GET", f"/rest/api/2/issue/{key}", params=[("fields", "attachment")]
        )
        rows = [
            attachment_row(a)
            for a in ((found or {}).get("fields") or {}).get("attachment") or []
            if isinstance(a, dict)
        ]
        if settings.kind == "images":
            rows = [r for r in rows if r["is_image"]]
        elif settings.kind == "tables":
            rows = [r for r in rows if r["filename"].lower().endswith(_TABLES)]
        output = AttachmentsOutput(attachments=rows, count=len(rows))
        return BlockResult(output, FOUND_PORT if rows else NOT_FOUND_PORT)
