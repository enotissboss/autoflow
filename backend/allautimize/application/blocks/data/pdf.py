"""Action ``file.read_pdf`` («Прочитать PDF», TZ-aurora, этап 11): the text of a PDF and its pages
as pictures for «ИИ: данные с фото» (a payment order with a stamp, an invoice, a resume).

The text is read by ``pypdf``; a page is drawn by PDFium (``pypdfium2``) and kept as a PNG of the
run (``ExecutionContext.keep_image``): the photo fields take the references. The PNG is made here
(``zlib``): no image library is needed for it.
"""

import asyncio
import io
import struct
import zlib
from typing import ClassVar

import pypdfium2 as pdfium
from pydantic import Field
from pypdf import PdfReader
from pypdf.errors import PdfReadError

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
from allautimize.application.blocks.data.files import FILE_SOURCES, MAX_FILE, download_file

__all__ = ["ReadPdf", "ReadPdfSettings", "ReadPdfOutput", "MAX_TEXT_PAGES", "MAX_IMAGE_PAGES"]

#: int: Most pages whose text is read.
MAX_TEXT_PAGES = 100
#: int: Most pages drawn as pictures.
MAX_IMAGE_PAGES = 5
#: int: Most characters of the text given on.
MAX_TEXT = 200_000
#: float: Scale of a drawn page: 2 — about 144 dpi, the stamp and the small print are readable.
_SCALE = 2.0


class ReadPdfSettings(BlockSettings):
    """Settings of ``file.read_pdf``."""

    source: str = choice_field("Откуда файл", FILE_SOURCES, "telegram")
    file_id: str = template_field(
        "Файл из Telegram (file_id)",
        default="",
        examples=["{{ n1.message.document.file_id }}"],
    )
    url: str = template_field(
        "Ссылка на файл",
        default="",
        examples=["{{ n2.attachments.0.url }}"],
        description="Для «Ссылка на файл» и «Вложение Jira»",
    )
    jira_credential_id: str = credential_field("Jira (для вложений)", JIRA_CREDENTIAL, default="")
    pages_as_images: int = Field(
        default=0,
        ge=0,
        le=MAX_IMAGE_PAGES,
        title="Сколько первых страниц дать картинками (для ИИ)",
        description=f"0 — только текст; до {MAX_IMAGE_PAGES}",
    )


class ReadPdfOutput(BlockOutput):
    """Output of ``file.read_pdf``."""

    text: str = Field(default="", title="Текст", description="Всех страниц подряд")
    pages: list[str] = Field(default_factory=list, title="Текст по страницам")
    page_count: int = Field(default=0, title="Сколько страниц")
    has_text: bool = Field(
        default=False, title="Есть текст", description="Нет — скан: читайте картинки через ИИ"
    )
    images: list[str] = Field(
        default_factory=list,
        title="Страницы картинками",
        description="Для «ИИ: данные с фото»: {{ nX.images }}",
    )


class ReadPdf(Block[ReadPdfSettings, ReadPdfOutput]):
    """Reads the text of a PDF and draws its first pages as pictures."""

    type: ClassVar[str] = "file.read_pdf"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"jira_credential_id"})
    category: ClassVar[BlockCategory] = BlockCategory.ACTION
    title: ClassVar[str] = "Прочитать PDF"
    description: ClassVar[str] = (
        "Достаёт текст PDF из Telegram, по ссылке или из Jira, а первые страницы — картинками "
        "для «ИИ: данные с фото» (печать, подпись, скан)."
    )
    timeout: ClassVar[float] = 120.0
    retry: ClassVar[RetryPolicy] = RetryPolicy(max_attempts=2)
    Settings = ReadPdfSettings
    Output = ReadPdfOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"page_count", "has_text"})

    async def run(
        self, settings: ReadPdfSettings, ctx: ExecutionContext
    ) -> BlockResult[ReadPdfOutput]:
        """Download the file, read its text and draw the pages.

        Raises:
            FatalError: No file, too big, not a PDF, or protected by a password.
            RetryableError: The source is unavailable.
        """
        content = await download_file(
            settings.source, settings.file_id, settings.url, settings.jira_credential_id, ctx
        )
        if len(content) > MAX_FILE:
            raise FatalError(f"Файл больше {MAX_FILE // 1024 // 1024} МБ")
        if not content.startswith(b"%PDF"):
            raise FatalError("Это не PDF")
        pages, count = await asyncio.to_thread(read_text, content)
        images = []
        if settings.pages_as_images:
            for png in await asyncio.to_thread(draw_pages, content, settings.pages_as_images):
                images.append(await ctx.keep_image(png))
        text = "\n\n".join(pages)[:MAX_TEXT]
        output = ReadPdfOutput(
            text=text, pages=pages, page_count=count, has_text=bool(text.strip()), images=images
        )
        return BlockResult(output)


def read_text(content: bytes) -> tuple[list[str], int]:
    """Text of the first :data:`MAX_TEXT_PAGES` pages and the number of pages.

    Raises:
        FatalError: Not readable, or protected by a password.
    """
    try:
        reader = PdfReader(io.BytesIO(content))
        if reader.is_encrypted:
            raise FatalError("PDF защищён паролем")
        pages = [(page.extract_text() or "").strip() for page in reader.pages[:MAX_TEXT_PAGES]]
        return pages, len(reader.pages)
    except (PdfReadError, ValueError, KeyError) as error:
        raise FatalError("PDF не читается: файл повреждён") from error


def draw_pages(content: bytes, count: int) -> list[bytes]:
    """The first ``count`` pages as PNG.

    Raises:
        FatalError: Not readable.
    """
    try:
        document = pdfium.PdfDocument(content)
    except pdfium.PdfiumError as error:
        raise FatalError("PDF не открывается для картинок") from error
    try:
        pictures = []
        for index in range(min(count, len(document))):
            bitmap = document[index].render(scale=_SCALE, rev_byteorder=True)
            pictures.append(png(bitmap.width, bitmap.height, bitmap.stride, bytes(bitmap.buffer)))
        return pictures
    finally:
        document.close()


def png(width: int, height: int, stride: int, rgb: bytes) -> bytes:
    """PNG of RGB pixels (rows of ``stride`` bytes)."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        )

    row = width * 3
    raw = b"".join(b"\x00" + rgb[y * stride : y * stride + row] for y in range(height))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw, 6))
        + chunk(b"IEND", b"")
    )
