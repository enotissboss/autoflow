"""Action ``file.read_table`` («Прочитать таблицу из файла», TZ-controls, этап 8).

A CSV, XLSX or TXT file of a Telegram message, of a Jira attachment or of a public link is read
in memory and given as rows: nothing is saved. XLSX is read with ``openpyxl`` (read-only, values
of the formulas) in a thread; rows and columns are limited, so a big file does not take the
memory of the executor.
"""

import asyncio
import csv
import io
import zipfile
from datetime import date, datetime, time
from typing import Any, ClassVar
from urllib.parse import urlparse
from uuid import UUID

from pydantic import Field

from allautimize.application.blocks.base import (
    Block,
    BlockCategory,
    BlockOutput,
    BlockResult,
    BlockSettings,
    ExecutionContext,
    FatalError,
    RetryPolicy,
    choice_field,
    credential_field,
    template_field,
)
from allautimize.application.blocks.credential_kinds import JIRA_CREDENTIAL
from allautimize.application.blocks.jira import api as jira

__all__ = [
    "ReadTable",
    "ReadTableSettings",
    "ReadTableOutput",
    "parse_table",
    "download_file",
    "FILE_SOURCES",
    "MAX_ROWS",
]

#: int: Most rows given (the header is not counted).
MAX_ROWS = 5000
#: int: Most columns of a row.
MAX_COLUMNS = 100
#: int: Biggest file, bytes (a Telegram bot downloads up to 20 MB, a link gives up to 2 MB).
MAX_FILE = 10 * 1024 * 1024
#: int: Longest text of one cell.
MAX_CELL = 5000
#: int: Most bytes of an XLSX after unpacking (a ZIP of 10 MB may unpack to gigabytes).
MAX_UNPACKED = 100 * 1024 * 1024
#: int: Most parts of an XLSX.
MAX_PARTS = 2000

FILE_SOURCES = {
    "telegram": "Файл из сообщения Telegram",
    "jira": "Вложение Jira",
    "url": "Ссылка на файл",
}
_FORMATS = {"auto": "По имени файла", "csv": "CSV", "xlsx": "XLSX (Excel)", "txt": "TXT (строки)"}
_DELIMITERS = {"auto": "Определить", ",": "Запятая", ";": "Точка с запятой", "\t": "Табуляция"}


class ReadTableSettings(BlockSettings):
    """Settings of ``file.read_table``."""

    source: str = choice_field("Откуда файл", FILE_SOURCES, "telegram")
    file_id: str = template_field(
        "Файл (file_id)",
        default="",
        examples=["{{ n1.message.document.file_id }}"],
        description="Для «Файл из сообщения Telegram»: файл, который получил бот автоматизации",
    )
    url: str = template_field(
        "Ссылка",
        default="",
        examples=["{{ n3.attachments.0.url }}", "https://example.com/report.csv"],
        description="Вложение Jira (url из «Jira: вложения карточки») или открытая ссылка",
    )
    jira_credential_id: str = credential_field("Jira (для вложений)", JIRA_CREDENTIAL, default="")
    filename: str = template_field(
        "Имя файла (для формата)",
        default="",
        examples=["{{ n1.message.document.file_name }}", "{{ n3.attachments.0.filename }}"],
        description="По расширению .csv / .xlsx / .txt; пусто — по ссылке или содержимому",
    )
    format: str = choice_field("Формат", _FORMATS, "auto")
    sheet: str = Field(
        default="", max_length=100, title="Лист XLSX", description="Пусто — первый лист"
    )
    header: bool = Field(
        default=True,
        title="Первая строка — заголовки",
        description="Иначе столбцы — 1, 2, 3…: {{ item.1 }}",
    )
    delimiter: str = choice_field("Разделитель CSV", _DELIMITERS, "auto")


class ReadTableOutput(BlockOutput):
    """Output of ``file.read_table``."""

    rows: list[dict[str, Any]] = Field(
        title="Строки", description="По заголовкам: {{ nX.rows.0.Сумма }}; TXT — поле text"
    )
    columns: list[str] = Field(default_factory=list, title="Заголовки столбцов")
    count: int = Field(title="Сколько строк")
    truncated: bool = Field(default=False, title="Файл длиннее предела — прочитано начало")
    format: str = Field(default="", title="Формат файла")


class ReadTable(Block[ReadTableSettings, ReadTableOutput]):
    """Reads the rows of a CSV, XLSX or TXT file in memory."""

    type: ClassVar[str] = "file.read_table"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset(
        {
            "filename",
            "format",
            "sheet",
            "header",
            "delimiter",
        }
    )
    category: ClassVar[BlockCategory] = BlockCategory.ACTION
    title: ClassVar[str] = "Прочитать таблицу из файла"
    description: ClassVar[str] = (
        "Строки CSV, XLSX или TXT из файла в Telegram, вложения Jira или по ссылке — для "
        "списков и фильтров. Файл не сохраняется."
    )
    timeout: ClassVar[float] = 90.0
    retry: ClassVar[RetryPolicy] = RetryPolicy(max_attempts=2)
    Settings = ReadTableSettings
    Output = ReadTableOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"format", "truncated"})

    async def run(
        self, settings: ReadTableSettings, ctx: ExecutionContext
    ) -> BlockResult[ReadTableOutput]:
        """Download the file and read its rows.

        Raises:
            FatalError: No file, too big, of an unknown format, or not readable.
            RetryableError: The source is unavailable.
        """
        content = await download_file(
            settings.source, settings.file_id, settings.url, settings.jira_credential_id, ctx
        )
        if len(content) > MAX_FILE:
            raise FatalError(f"Файл больше {MAX_FILE // 1024 // 1024} МБ")
        kind = settings.format if settings.format != "auto" else _format_of(settings, content)
        delimiter = "" if settings.delimiter == "auto" else settings.delimiter
        rows, columns, truncated = await asyncio.to_thread(
            parse_table, content, kind, settings.header, delimiter, settings.sheet.strip()
        )
        return BlockResult(
            ReadTableOutput(
                rows=rows, columns=columns, count=len(rows), truncated=truncated, format=kind
            )
        )


async def download_file(
    source: str, file_id: str, url: str, jira_credential_id: str, ctx: ExecutionContext
) -> bytes:
    """Bytes of a file: of a Telegram message, an attachment of Jira, or a link.

    Also «Прочитать PDF» (TZ-aurora, этап 11).

    Raises:
        FatalError: No file or link, no Jira credential, the site refused it, too big.
        RetryableError: The source is unavailable.
    """
    if source == "telegram":
        if not file_id.strip():
            raise FatalError("Нет файла: укажите file_id документа из сообщения")
        return await ctx.download_telegram_file(file_id.strip())
    url = url.strip()
    if not url.startswith(("http://", "https://")):
        raise FatalError("Укажите ссылку на файл (https://…)")
    http = await ctx.http()
    if source == "jira":
        if not jira_credential_id.strip():
            raise FatalError("Выберите подключение Jira")
        try:
            credential = UUID(jira_credential_id.strip())
        except ValueError as error:
            raise FatalError("Выберите подключение из списка") from error
        data = await ctx.credential(credential, JIRA_CREDENTIAL)
        return await jira.download(http, data, url)
    reply = await http.request("GET", url, timeout=30.0)
    if not 200 <= reply.status < 300:
        raise FatalError(f"Файл не скачан: сайт ответил {reply.status}")
    if reply.truncated:
        raise FatalError("Файл по ссылке больше 2 МБ")
    return reply.content


def _format_of(settings: ReadTableSettings, content: bytes) -> str:
    """Format by the name of the file, the link, or the content (XLSX is a ZIP)."""
    for name in (settings.filename, urlparse(settings.url.strip()).path):
        lower = name.strip().lower()
        if lower.endswith(".xlsx"):
            return "xlsx"
        if lower.endswith((".csv", ".tsv")):
            return "csv"
        if lower.endswith(".txt"):
            return "txt"
        if lower.endswith((".xls", ".xlsm", ".ods")):
            raise FatalError("Читаются CSV, XLSX и TXT: сохраните таблицу как .xlsx или .csv")
    return "xlsx" if content.startswith(b"PK") else "csv"


def _text(content: bytes) -> str:
    """Text of a file: UTF-8 (with BOM too), else Windows-1251 (CSV of Excel in Russian)."""
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return content.decode("cp1251", errors="replace")


def _cell(value: Any) -> Any:
    """Value of a cell for the next blocks: numbers stay numbers, dates become ISO texts."""
    if value is None:
        return ""
    if isinstance(value, (datetime, date, time)):
        return value.isoformat()
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, (int, float, bool)):
        return value
    return str(value)[:MAX_CELL]


def _records(lines: Any, header: bool) -> tuple[list[dict[str, Any]], list[str], bool]:
    """Rows of cells → records by the headers (or by numbers of columns)."""
    columns: list[str] = []
    rows: list[dict[str, Any]] = []
    for cells in lines:
        cells = [_cell(c) for c in list(cells)[:MAX_COLUMNS]]
        while cells and not str(cells[-1]).strip():
            cells.pop()  # XLSX pads a row with empty cells up to max_col
        if not cells:
            continue  # an empty row
        if header and not columns:
            columns = _headers(cells)
            continue
        if len(rows) >= MAX_ROWS:
            return rows, columns, True
        names = columns or [str(i) for i in range(1, len(cells) + 1)]
        if len(names) < len(cells):
            names = names + [str(i) for i in range(len(names) + 1, len(cells) + 1)]
        rows.append({names[i]: cells[i] if i < len(cells) else "" for i in range(len(names))})
    return rows, columns, False


def _headers(cells: list[Any]) -> list[str]:
    """Names of the columns: empty — its number, a repeated one — «Сумма (2)»."""
    names: list[str] = []
    for index, cell in enumerate(cells, start=1):
        name = str(cell).strip() or str(index)
        base, number = name, 2
        while name in names:
            name, number = f"{base} ({number})", number + 1
        names.append(name)
    return names


def parse_table(
    content: bytes, kind: str, header: bool, delimiter: str = "", sheet: str = ""
) -> tuple[list[dict[str, Any]], list[str], bool]:
    """Rows of a file: (records, headers, cut at the limit).

    Raises:
        FatalError: The file is not of the format, or XLSX cannot be read here.
    """
    if kind == "txt":
        lines = [line for line in _text(content).splitlines() if line.strip()]
        rows = [{"text": line[:MAX_CELL]} for line in lines[:MAX_ROWS]]
        return rows, ["text"], len(lines) > MAX_ROWS
    if kind == "csv":
        text = _text(content)
        if not delimiter:
            try:
                delimiter = csv.Sniffer().sniff(text[:5000], delimiters=",;\t").delimiter
            except csv.Error:
                delimiter = ";" if text[:5000].count(";") > text[:5000].count(",") else ","
        try:
            return _records(csv.reader(io.StringIO(text), delimiter=delimiter), header)
        except csv.Error as error:
            raise FatalError(f"Файл не читается как CSV: {error}"[:300]) from error
    if kind == "xlsx":
        return _xlsx(content, header, sheet)
    raise FatalError(f"Неизвестный формат: {kind}")


def _xlsx(content: bytes, header: bool, sheet: str) -> tuple[list[dict[str, Any]], list[str], bool]:
    """Rows of a sheet of an XLSX book (values of formulas as Excel saved them)."""
    try:
        import openpyxl  # imported here: only XLSX needs it
    except ImportError as error:
        raise FatalError("Чтение XLSX не установлено на сервере (openpyxl)") from error
    _check_xlsx(content)
    try:
        book = openpyxl.load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    except Exception as error:  # a broken or a not-XLSX file: openpyxl raises many kinds
        raise FatalError("Файл не читается как XLSX") from error
    try:
        if sheet and sheet not in book.sheetnames:
            raise FatalError(
                f"В книге нет листа «{sheet}». Есть: {', '.join(book.sheetnames)}"[:300]
            )
        page = book[sheet] if sheet else book.worksheets[0]
        # Lazy: stops at the limit. A broken sheet raises while it is read, not when opened.
        return _records(page.iter_rows(values_only=True, max_col=MAX_COLUMNS), header)
    except FatalError:
        raise
    except Exception as error:  # the same: a broken sheet of a book
        raise FatalError("Лист XLSX не читается: файл повреждён") from error
    finally:
        book.close()


def _check_xlsx(content: bytes) -> None:
    """An XLSX is a ZIP of XML parts: not a ZIP bomb, and no DTD in any part.

    Excel never writes ``<!DOCTYPE`` / ``<!ENTITY``: such a file is made to read files of the
    server (XXE) or to fill its memory (billion laughs), whatever parser openpyxl takes.

    Raises:
        FatalError: Not a ZIP, too big unpacked, too many parts, or a part with a DTD.
    """
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile as error:
        raise FatalError("Файл не читается как XLSX") from error
    with archive:
        parts = archive.infolist()
        if len(parts) > MAX_PARTS or sum(p.file_size for p in parts) > MAX_UNPACKED:
            raise FatalError("XLSX слишком большой после распаковки")
        for part in parts:
            if not part.filename.lower().endswith((".xml", ".rels", ".vml")):
                continue
            with archive.open(part) as stream:
                data = stream.read(MAX_UNPACKED + 1)
            if len(data) > MAX_UNPACKED:  # the sizes in the ZIP lied
                raise FatalError("XLSX слишком большой после распаковки")
            head = data.lower()
            if b"<!doctype" in head or b"<!entity" in head:
                raise FatalError(
                    "XLSX с недопустимым содержимым (DTD): сохраните файл заново в Excel"
                )
