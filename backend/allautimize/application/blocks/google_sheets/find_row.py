"""Action ``google_sheets.find_row``: the first row with a value in a column, by headers."""

from typing import ClassVar

from pydantic import Field, field_validator

from allautimize.application.blocks.base import (
    BlockOutput,
    BlockResult,
    Port,
    SheetsClient,
    template_field,
)
from allautimize.application.blocks.google_sheets.a1 import WHOLE_SHEET, column_index, sheet_range
from allautimize.application.blocks.google_sheets.base import (
    GoogleSheetsBlock,
    GoogleSheetsSettings,
)

__all__ = ["FindRow", "FindRowSettings", "FindRowOutput", "FOUND_PORT", "NOT_FOUND_PORT"]

FOUND_PORT = "found"
NOT_FOUND_PORT = "not_found"


class FindRowSettings(GoogleSheetsSettings):
    """Settings of ``google_sheets.find_row``: the first row of the sheet is headers."""

    sheet: str = Field(default="", title="Лист (пусто — первый)", examples=["Заявки"])
    column: str = Field(
        title="В каком столбце искать",
        min_length=1,
        examples=["Телефон"],
        description="Заголовок столбца или его буква (C)",
    )
    value: str = template_field("Что искать", examples=["{{ n1.text }}"])

    @field_validator("sheet")
    @classmethod
    def _sheet(cls, value: str) -> str:
        return value.strip()


class FindRowOutput(BlockOutput):
    """Output of ``google_sheets.find_row``."""

    found: bool = Field(title="Строка найдена")
    row_number: int = Field(default=0, title="Номер строки")
    row: dict[str, str] = Field(default_factory=dict, title="Ячейки строки по заголовкам")
    values: list[str] = Field(default_factory=list, title="Ячейки строки по порядку")


class FindRow(GoogleSheetsBlock[FindRowSettings, FindRowOutput]):
    """Finds the first row where a column has the value (case and spaces do not matter)."""

    type: ClassVar[str] = "google_sheets.find_row"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Найти строку в Google Таблице"
    description: ClassVar[str] = (
        "Находит первую строку, где в столбце нужное значение; даёт её ячейки и номер."
    )
    ports: ClassVar[tuple[Port, ...]] = (
        Port(FOUND_PORT, "Найдена"),
        Port(NOT_FOUND_PORT, "Не найдена"),
    )
    Settings = FindRowSettings
    Output = FindRowOutput

    async def call(
        self, sheets: SheetsClient, settings: FindRowSettings
    ) -> BlockResult[FindRowOutput]:
        """Read the sheet and look for the value under the header row.

        Raises:
            FatalError: No such column; no access to the spreadsheet.
        """
        values = await sheets.read_range(
            settings.spreadsheet_id, sheet_range(settings.sheet, WHOLE_SHEET)
        )
        headers = values[0] if values else []
        column = column_index(settings.column, headers)
        wanted = settings.value.strip().casefold()
        for offset, cells in enumerate(values[1:]):
            cell = cells[column] if column < len(cells) else ""
            if cell.strip().casefold() == wanted:
                padded = cells + [""] * (len(headers) - len(cells))
                row = {h or f"col{i + 1}": padded[i] for i, h in enumerate(headers)}
                output = FindRowOutput(found=True, row_number=offset + 2, row=row, values=padded)
                return BlockResult(output, FOUND_PORT)
        return BlockResult(FindRowOutput(found=False), NOT_FOUND_PORT)
