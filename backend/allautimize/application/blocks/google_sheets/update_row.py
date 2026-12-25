"""Actions that change rows: ``google_sheets.update_row``, ``write_cell`` and ``delete_row``."""

from typing import ClassVar

from pydantic import Field, field_validator

from allautimize.application.blocks.base import (
    BlockOutput,
    BlockResult,
    FatalError,
    SheetsClient,
    template_field,
)
from allautimize.application.blocks.google_sheets.a1 import (
    column_index,
    column_letter,
    parse_row_number,
    sheet_range,
)
from allautimize.application.blocks.google_sheets.base import (
    GoogleSheetsBlock,
    GoogleSheetsSettings,
)

__all__ = [
    "UpdateRow",
    "UpdateRowSettings",
    "WriteCell",
    "WriteCellSettings",
    "DeleteRow",
    "DeleteRowSettings",
]

#: int: Most cells changed by one block.
MAX_CELLS = 30


class _SheetRowSettings(GoogleSheetsSettings):
    sheet: str = Field(default="", title="Лист (пусто — первый)", examples=["Заявки"])
    row_number: str = template_field(
        "Номер строки", examples=["{{ n3.row_number }}"], description="Обычно из «Найти строку»"
    )

    @field_validator("sheet")
    @classmethod
    def _sheet(cls, value: str) -> str:
        return value.strip()


class UpdateRowSettings(_SheetRowSettings):
    """Settings of ``google_sheets.update_row``."""

    cells: list[str] = template_field(
        "Что поменять",
        min_length=1,
        max_length=MAX_CELLS,
        examples=[["Статус = Готово", "Ответ = {{ n4.text }}"]],
        description="По строке на ячейку: «Заголовок = значение» (или буква столбца: «C = …»)",
    )


class UpdateRowOutput(BlockOutput):
    """Output of ``google_sheets.update_row``."""

    updated: int = Field(title="Изменено ячеек")


class UpdateRow(GoogleSheetsBlock[UpdateRowSettings, UpdateRowOutput]):
    """Changes chosen cells of a row by its number."""

    type: ClassVar[str] = "google_sheets.update_row"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Изменить строку Google Таблицы"
    description: ClassVar[str] = "Меняет выбранные ячейки строки по её номеру."
    Settings = UpdateRowSettings
    Output = UpdateRowOutput

    async def call(
        self, sheets: SheetsClient, settings: UpdateRowSettings
    ) -> BlockResult[UpdateRowOutput]:
        """Find the columns by the header row and write each cell.

        Raises:
            FatalError: A line is not «Заголовок = значение»; no such column or access.
        """
        row = parse_row_number(settings.row_number)
        headers_rows = await sheets.read_range(
            settings.spreadsheet_id, sheet_range(settings.sheet, "1:1")
        )
        headers = headers_rows[0] if headers_rows else []
        updates: list[tuple[str, str]] = []
        for line in settings.cells:
            name, sep, value = line.partition("=")
            if not sep or not name.strip():
                raise FatalError(f"«{line[:40]}»: нужно «Заголовок = значение»")
            letter = column_letter(column_index(name, headers))
            updates.append((f"{letter}{row}", value.strip()))
        for cell, value in updates:
            await sheets.update_values(
                settings.spreadsheet_id, sheet_range(settings.sheet, cell), [[value]]
            )
        return BlockResult(UpdateRowOutput(updated=len(updates)))


class WriteCellSettings(GoogleSheetsSettings):
    """Settings of ``google_sheets.write_cell``."""

    address: str = template_field(
        "Ячейка", min_length=1, examples=["Итоги!B2"], description="Адрес вроде B2 или Лист!B2"
    )
    value: str = template_field("Значение", default="")


class WriteCellOutput(BlockOutput):
    """Output of ``google_sheets.write_cell``."""

    updated_range: str = Field(title="Записанная ячейка", examples=["Итоги!B2"])


class WriteCell(GoogleSheetsBlock[WriteCellSettings, WriteCellOutput]):
    """Writes one value into a cell."""

    type: ClassVar[str] = "google_sheets.write_cell"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Записать в ячейку Google Таблицы"
    description: ClassVar[str] = "Записывает одно значение в ячейку, например «Итоги!B2»."
    Settings = WriteCellSettings
    Output = WriteCellOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"updated_range"})

    async def call(
        self, sheets: SheetsClient, settings: WriteCellSettings
    ) -> BlockResult[WriteCellOutput]:
        """Write the value as typed by a user (numbers and formulas work)."""
        updated = await sheets.update_values(
            settings.spreadsheet_id, settings.address.strip(), [[settings.value]]
        )
        return BlockResult(WriteCellOutput(updated_range=updated))


class DeleteRowSettings(_SheetRowSettings):
    """Settings of ``google_sheets.delete_row``."""


class DeleteRowOutput(BlockOutput):
    """Output of ``google_sheets.delete_row``."""

    deleted_row: int = Field(title="Удалённая строка")


class DeleteRow(GoogleSheetsBlock[DeleteRowSettings, DeleteRowOutput]):
    """Deletes a row by its number; the rows below move up."""

    type: ClassVar[str] = "google_sheets.delete_row"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Удалить строку Google Таблицы"
    description: ClassVar[str] = "Удаляет строку по номеру; строки ниже поднимаются."
    Settings = DeleteRowSettings
    Output = DeleteRowOutput

    async def call(
        self, sheets: SheetsClient, settings: DeleteRowSettings
    ) -> BlockResult[DeleteRowOutput]:
        """Delete the row.

        Raises:
            FatalError: Not a row number; no such sheet or access.
        """
        row = parse_row_number(settings.row_number)
        await sheets.delete_row(settings.spreadsheet_id, settings.sheet, row)
        return BlockResult(DeleteRowOutput(deleted_row=row))
