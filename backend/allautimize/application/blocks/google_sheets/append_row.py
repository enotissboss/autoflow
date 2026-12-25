"""Action ``google_sheets.append_row``: add a row to a sheet (Р10)."""

from typing import ClassVar

from pydantic import Field, field_validator

from allautimize.application.blocks.base import (
    BlockOutput,
    BlockResult,
    SheetsClient,
    template_field,
)
from allautimize.application.blocks.google_sheets.base import (
    GoogleSheetsBlock,
    GoogleSheetsSettings,
)

__all__ = ["AppendRow", "AppendRowSettings", "AppendRowOutput"]

#: int: Most cells in one appended row.
MAX_CELLS = 50


class AppendRowSettings(GoogleSheetsSettings):
    """Settings of ``google_sheets.append_row``."""

    sheet: str = Field(default="", title="Лист (пусто — первый)", examples=["Заявки"])
    values: list[str] = template_field(
        "Значения ячеек по порядку",
        min_length=1,
        max_length=MAX_CELLS,
        examples=[
            ["{{ n1.message.date }}", "{{ n1.message.from.username }}", "{{ n1.message.text }}"]
        ],
    )

    @field_validator("sheet")
    @classmethod
    def _sheet(cls, value: str) -> str:
        return value.strip()


class AppendRowOutput(BlockOutput):
    """Output of ``google_sheets.append_row``."""

    updated_range: str = Field(title="Диапазон добавленной строки", examples=["Заявки!A12:C12"])


class AppendRow(GoogleSheetsBlock[AppendRowSettings, AppendRowOutput]):
    """Adds a row after the table of a Google spreadsheet sheet."""

    type: ClassVar[str] = "google_sheets.append_row"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Добавить строку в Google Таблицу"
    description: ClassVar[str] = "Дописывает строку в конец таблицы на листе: значения по ячейкам."
    Settings = AppendRowSettings
    Output = AppendRowOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"updated_range"})

    async def call(
        self, sheets: SheetsClient, settings: AppendRowSettings
    ) -> BlockResult[AppendRowOutput]:
        """Append the row; values are entered as by a user (numbers, dates are recognised)."""
        updated = await sheets.append_row(settings.spreadsheet_id, settings.sheet, settings.values)
        return BlockResult(AppendRowOutput(updated_range=updated))
