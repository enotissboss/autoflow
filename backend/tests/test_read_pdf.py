"""«Прочитать PDF» (TZ-aurora, этап 11): текст по страницам, страницы картинками PNG для ИИ,
понятные ошибки; общее скачивание файла с «Прочитать таблицу из файла».

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import asyncio
import struct
import sys
import types
import unittest
import zlib
from typing import Any
from unittest.mock import AsyncMock, MagicMock

try:  # without .env the real settings do not load; these tests do not need them
    import allautimize.core.settings  # noqa: F401
except Exception:
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.blocks.base import FatalError  # noqa: E402
from allautimize.application.blocks.data.pdf import png  # noqa: E402
from allautimize.application.blocks.registry import default_registry  # noqa: E402

BLOCK = default_registry().get("file.read_pdf", 1)


def _pdf(*texts: str) -> bytes:
    """A real PDF: one page per text, Helvetica, with a correct table of offsets."""
    objects: list[bytes] = []
    pages = len(texts)
    kids = " ".join(f"{3 + i * 2} 0 R" for i in range(pages))
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(f"<< /Type /Pages /Kids [{kids}] /Count {pages} >>".encode())
    font = 3 + pages * 2
    for i, text in enumerate(texts):
        stream = f"BT /F1 18 Tf 40 100 Td ({text}) Tj ET".encode()
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 200] /Contents {4 + i * 2} 0 R "
            f"/Resources << /Font << /F1 {font} 0 R >> >> >>".encode()
        )
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
    objects.append(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    out = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % o for o in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    return bytes(out)


def _run(content: bytes, **settings: Any) -> tuple[Any, MagicMock]:
    ctx = MagicMock()
    ctx.download_telegram_file = AsyncMock(return_value=content)
    kept: list[bytes] = []

    async def keep(data: bytes) -> str:
        kept.append(data)
        return f"shot:run:{len(kept)}"

    ctx.keep_image = keep
    ctx.kept = kept
    parsed = BLOCK.parse_settings({"file_id": "doc1", **settings})
    return asyncio.run(BLOCK.run(parsed, ctx)).output, ctx


class ReadPdfTest(unittest.TestCase):
    def test_text_by_pages(self) -> None:
        output, ctx = _run(_pdf("Platezhnoe poruchenie 17", "Summa 70000 RUB"))
        self.assertEqual(output.page_count, 2)
        self.assertIn("poruchenie 17", output.pages[0])
        self.assertIn("70000", output.text)
        self.assertTrue(output.has_text)
        self.assertEqual(output.images, [])
        ctx.download_telegram_file.assert_awaited_once_with("doc1")

    def test_pages_as_pictures(self) -> None:
        output, ctx = _run(_pdf("one", "two", "three"), pages_as_images=2)
        self.assertEqual(output.images, ["shot:run:1", "shot:run:2"])
        picture = ctx.kept[0]
        self.assertTrue(picture.startswith(b"\x89PNG\r\n\x1a\n"))
        width, height = struct.unpack(">II", picture[16:24])
        self.assertEqual((width, height), (600, 400))  # 300×200 points at scale 2

    def test_not_a_pdf_and_broken(self) -> None:
        with self.assertRaises(FatalError):
            _run(b"PK\x03\x04 a zip")
        with self.assertRaises(FatalError):
            _run(b"%PDF-1.4\n garbage")

    def test_at_most_five_pictures(self) -> None:
        with self.assertRaises(FatalError):
            BLOCK.parse_settings({"file_id": "x", "pages_as_images": 6})


class PngTest(unittest.TestCase):
    def test_png_rows_with_stride(self) -> None:
        # 2×2 red/green/blue/white; each row padded to 8 bytes.
        rgb = bytes([255, 0, 0, 0, 255, 0, 9, 9, 0, 0, 255, 255, 255, 255, 9, 9])
        picture = png(2, 2, 8, rgb)
        start = picture.index(b"IDAT") + 4
        length = struct.unpack(">I", picture[start - 8 : start - 4])[0]
        raw = zlib.decompress(picture[start : start + length])
        self.assertEqual(raw, b"\x00" + rgb[0:6] + b"\x00" + rgb[8:14])


if __name__ == "__main__":
    unittest.main()
