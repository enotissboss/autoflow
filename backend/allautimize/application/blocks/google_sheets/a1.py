"""A1 notation for the Google Sheets blocks: sheet names, column letters, header lookup."""

import re

from allautimize.application.blocks.base import FatalError

__all__ = [
    "sheet_range",
    "column_letter",
    "column_index",
    "parse_row_number",
    "WHOLE_SHEET",
]

#: str: Columns read to find rows: wide enough for any form-like table.
WHOLE_SHEET = "A:ZZ"
#: re.Pattern: Column letters «A», «BC».
_LETTERS = re.compile(r"^[A-Za-z]{1,3}$")


def sheet_range(sheet: str, range_: str) -> str:
    """«'Лист'!A1:B2»; an empty sheet — the first sheet of the spreadsheet."""
    sheet = sheet.strip()
    if not sheet:
        return range_
    return "'" + sheet.replace("'", "''") + "'!" + range_


def column_letter(index: int) -> str:
    """0 → «A», 26 → «AA»."""
    letters = ""
    index += 1
    while index:
        index, rest = divmod(index - 1, 26)
        letters = chr(ord("A") + rest) + letters
    return letters


def column_index(spec: str, headers: list[str]) -> int:
    """Column by its header (case and spaces do not matter) or by its letters.

    Raises:
        FatalError: No such column.
    """
    wanted = spec.strip().casefold()
    for i, header in enumerate(headers):
        if header.strip().casefold() == wanted:
            return i
    if _LETTERS.match(spec.strip()):
        index = 0
        for char in spec.strip().upper():
            index = index * 26 + (ord(char) - ord("A") + 1)
        return index - 1
    shown = ", ".join(h for h in headers if h)[:120] or "нет заголовков"
    raise FatalError(f"Нет столбца «{spec.strip()}». Заголовки: {shown}")


def parse_row_number(value: str) -> int:
    """Row number from settings or data (1 — the first row of the sheet).

    Raises:
        FatalError: Not a row number.
    """
    text = str(value).strip()
    if not text.isdigit() or int(text) < 1:
        raise FatalError(f"Номер строки: «{text[:40] or 'пусто'}» — нужно целое число от 1")
    return int(text)
