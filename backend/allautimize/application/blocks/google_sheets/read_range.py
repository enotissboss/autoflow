"""Action ``google_sheets.read_range``: read a range of a spreadsheet."""

from typing import ClassVar

from pydantic import Field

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

__all__ = ["ReadRange", "ReadRangeSettings", "ReadRangeOutput", "CELL_SEPARATOR"]

#: str: Separator of the cells in ``text`` (Р11).
CELL_SEPARATOR = " | "


class ReadRangeSettings(GoogleSheetsSettings):
    """Settings of ``google_sheets.read_range``."""

    range: str = template_field(
        "Диапазон", min_length=1, examples=["Лист1!A1:C10"], description="Лист и ячейки"
    )
    header_row: bool = Field(default=False, title="Первая строка — заголовки")


class ReadRangeOutput(BlockOutput):
    """Output of ``google_sheets.read_range``."""

    values: list[list[str]] = Field(
        title="Строки списками ячеек", description="{{ nX.values.0.1 }} — строка 1, ячейка 2"
    )
    rows: list[dict[str, str]] = Field(
        default_factory=list, title="Строки по заголовкам (если первая строка — заголовки)"
    )
    text: str = Field(default="", title="Текстом: строка на строку, ячейки через « | »")
    row_count: int = Field(default=0, title="Сколько строк")


class ReadRange(GoogleSheetsBlock[ReadRangeSettings, ReadRangeOutput]):
    """Reads values of a range of a Google spreadsheet."""

    type: ClassVar[str] = "google_sheets.read_range"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Прочитать диапазон Google Таблицы"
    description: ClassVar[str] = (
        "Читает ячейки таблицы: списками, по заголовкам или текстом для сообщения."
    )
    Settings = ReadRangeSettings
    Output = ReadRangeOutput

    async def call(
        self, sheets: SheetsClient, settings: ReadRangeSettings
    ) -> BlockResult[ReadRangeOutput]:
        """Read the range; with headers the first row names the fields of ``rows``."""
        values = await sheets.read_range(settings.spreadsheet_id, settings.range.strip())
        data = values
        rows: list[dict[str, str]] = []
        if settings.header_row and values:
            headers = [header or f"col{i + 1}" for i, header in enumerate(values[0])]
            data = values[1:]
            rows = [
                {header: (row[i] if i < len(row) else "") for i, header in enumerate(headers)}
                for row in data
            ]
        text = "\n".join(CELL_SEPARATOR.join(row) for row in values)
        return BlockResult(ReadRangeOutput(values=data, rows=rows, text=text, row_count=len(data)))
