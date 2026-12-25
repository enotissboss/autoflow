"""Notion blocks: add, find and update rows of a database, add text to a page."""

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
    credential_field,
    template_field,
)
from allautimize.application.blocks.credential_kinds import NOTION_CREDENTIAL
from allautimize.application.blocks.http.service import (
    FieldValue,
    ServiceBlock,
    options_field,
    plain,
    to_number,
)
from allautimize.application.blocks.notion.api import call, database, notion_id, row_of, to_property

__all__ = ["NotionAddRow", "NotionFindRows", "NotionUpdateRow", "NotionAppendText"]

FOUND_PORT = "found"
NOT_FOUND_PORT = "not_found"
#: int: Rows a search gives.
MAX_ROWS = 20


class _Settings(BlockSettings):
    credential_id: UUID = credential_field("Notion")


class RowOutput(BlockOutput):
    """A page of a database."""

    id: str = Field(default="", title="ID страницы")
    url: str = Field(default="", title="Ссылка")


async def _properties(
    http: HttpClient, data: dict[str, Any], database_id: str, fields: list[FieldValue]
) -> dict[str, Any]:
    """Values of the fields by the columns of the database.

    Raises:
        FatalError: No such column.
    """
    columns = await database(http, data, database_id)
    out: dict[str, Any] = {}
    for field in fields:
        schema = columns.get(field.name)
        if schema is None:
            known = ", ".join(columns)[:200]
            raise FatalError(f"В базе нет колонки «{field.name}». Есть: {known}")
        out[field.name] = to_property(field.name, schema, field.value)
    return out


class AddRowSettings(_Settings):
    """Settings of ``notion.add_row``."""

    database: str = options_field("База", "notion.databases", min_length=1)
    fields: list[FieldValue] = Field(
        default_factory=list, min_length=1, max_length=50, title="Колонки (название — значение)"
    )


class NotionAddRow(ServiceBlock[AddRowSettings, RowOutput]):
    """Adds a row (a page) to a database."""

    type: ClassVar[str] = "notion.add_row"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Notion: добавить запись в базу"
    description: ClassVar[str] = "Добавляет строку в базу Notion: значения по названиям колонок."
    credential_type: ClassVar[str | None] = NOTION_CREDENTIAL
    Settings = AddRowSettings
    Output = RowOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"id", "url"})

    async def call(
        self, http: HttpClient, data: dict[str, Any], settings: AddRowSettings
    ) -> BlockResult[RowOutput]:
        """``POST /pages`` with the database as the parent."""
        database_id = notion_id(settings.database, "База")
        properties = await _properties(http, data, database_id, settings.fields)
        page = await call(
            http,
            data,
            "POST",
            "/pages",
            {"parent": {"database_id": database_id}, "properties": properties},
        )
        return BlockResult(RowOutput(id=str(page.get("id", "")), url=str(page.get("url", ""))))


class FindRowsSettings(_Settings):
    """Settings of ``notion.find_rows``."""

    database: str = options_field("База", "notion.databases", min_length=1)
    column: str = options_field("Колонка", "notion.columns", parent="database", min_length=1)
    value: str = template_field("Значение", min_length=1)


class FoundRow(BlockOutput):
    """A row found."""

    id: str = ""
    url: str = ""
    fields: dict[str, Any] = Field(default_factory=dict, title="Колонки")


class FindRowsOutput(BlockOutput):
    """Output of ``notion.find_rows``."""

    found: bool = Field(title="Найдено")
    count: int = Field(default=0, title="Сколько найдено")
    first: FoundRow = Field(default_factory=FoundRow, title="Первая запись")
    rows: list[FoundRow] = Field(default_factory=list, title="Записи")


class NotionFindRows(ServiceBlock[FindRowsSettings, FindRowsOutput]):
    """Finds rows of a database where a column equals the value."""

    type: ClassVar[str] = "notion.find_rows"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Notion: найти записи"
    description: ClassVar[str] = "Ищет в базе записи, где колонка равна значению (до 20)."
    credential_type: ClassVar[str | None] = NOTION_CREDENTIAL
    ports: ClassVar[tuple[Port, ...]] = (
        Port(FOUND_PORT, "Найдено"),
        Port(NOT_FOUND_PORT, "Не найдено"),
    )
    Settings = FindRowsSettings
    Output = FindRowsOutput
    history_fields: ClassVar[frozenset[str]] = frozenset(
        {
            "first.id",
            "first.url",
            "rows[].id",
            "rows[].url",
        }
    )

    async def call(
        self, http: HttpClient, data: dict[str, Any], settings: FindRowsSettings
    ) -> BlockResult[FindRowsOutput]:
        """``POST /databases/{id}/query`` with a filter «равно» by the type of the column."""
        database_id = notion_id(settings.database, "База")
        columns = await database(http, data, database_id)
        schema = columns.get(settings.column)
        if schema is None:
            raise FatalError(f"В базе нет колонки «{settings.column}»")
        kind = str(schema.get("type"))
        value: Any = plain(settings.value).strip()
        if kind == "number":
            value = to_number(value, settings.column)
            condition = {"equals": value}
        elif kind == "checkbox":
            condition = {"equals": value.casefold() in ("true", "1", "да", "yes")}
        elif kind in ("select", "status"):
            condition = {"equals": value}
        elif kind == "multi_select":
            condition = {"contains": value}
        elif kind in ("title", "rich_text", "email", "phone_number", "url"):
            condition = {"equals": value}
        else:
            raise FatalError(f"По колонке типа {kind} искать нельзя")
        found = await call(
            http,
            data,
            "POST",
            f"/databases/{database_id}/query",
            {"filter": {"property": settings.column, kind: condition}, "page_size": MAX_ROWS},
        )
        rows = [FoundRow.model_validate(row_of(p)) for p in (found or {}).get("results", [])]
        if not rows:
            return BlockResult(FindRowsOutput(found=False), NOT_FOUND_PORT)
        output = FindRowsOutput(found=True, count=len(rows), first=rows[0], rows=rows)
        return BlockResult(output, FOUND_PORT)


class UpdateRowSettings(_Settings):
    """Settings of ``notion.update_row``."""

    page: str = template_field(
        "Запись (ссылка или ID)", min_length=1, examples=["{{ n2.first.id }}"]
    )
    fields: list[FieldValue] = Field(
        default_factory=list,
        min_length=1,
        max_length=50,
        title="Колонки (название — новое значение)",
    )


class NotionUpdateRow(ServiceBlock[UpdateRowSettings, RowOutput]):
    """Changes columns of a row of a database."""

    type: ClassVar[str] = "notion.update_row"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Notion: обновить запись"
    description: ClassVar[str] = "Меняет значения колонок у записи базы Notion."
    credential_type: ClassVar[str | None] = NOTION_CREDENTIAL
    Settings = UpdateRowSettings
    Output = RowOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"id", "url"})

    async def call(
        self, http: HttpClient, data: dict[str, Any], settings: UpdateRowSettings
    ) -> BlockResult[RowOutput]:
        """``GET /pages/{id}`` for its database, then ``PATCH /pages/{id}``."""
        page_id = notion_id(settings.page, "Запись")
        page = await call(http, data, "GET", f"/pages/{page_id}") or {}
        database_id = str((page.get("parent") or {}).get("database_id", "")).replace("-", "")
        if not database_id:
            raise FatalError("Эта страница не запись базы: менять колонки можно только у записей")
        properties = await _properties(http, data, database_id, settings.fields)
        updated = await call(http, data, "PATCH", f"/pages/{page_id}", {"properties": properties})
        return BlockResult(
            RowOutput(id=str(updated.get("id", "")), url=str(updated.get("url", "")))
        )


class AppendTextSettings(_Settings):
    """Settings of ``notion.append_text``."""

    page: str = template_field("Страница (ссылка или ID)", min_length=1)
    text: str = template_field("Текст", min_length=1, max_length=50_000)


class NotionAppendText(ServiceBlock[AppendTextSettings, RowOutput]):
    """Adds paragraphs of text to the end of a page."""

    type: ClassVar[str] = "notion.append_text"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Notion: дописать текст на страницу"
    description: ClassVar[str] = "Добавляет текст в конец страницы Notion: по абзацу на строку."
    credential_type: ClassVar[str | None] = NOTION_CREDENTIAL
    Settings = AppendTextSettings
    Output = RowOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"id", "url"})

    async def call(
        self, http: HttpClient, data: dict[str, Any], settings: AppendTextSettings
    ) -> BlockResult[RowOutput]:
        """``PATCH /blocks/{page}/children`` with paragraphs."""
        page_id = notion_id(settings.page, "Страница")
        lines = [line for line in settings.text.splitlines() if line.strip()][:100]
        children = [
            {
                "object": "block",
                "type": "paragraph",
                "paragraph": {"rich_text": [{"type": "text", "text": {"content": line[:2000]}}]},
            }
            for line in lines
        ]
        await call(http, data, "PATCH", f"/blocks/{page_id}/children", {"children": children})
        return BlockResult(RowOutput(id=page_id))
