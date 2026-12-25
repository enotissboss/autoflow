"""Справочник блоков Docs (``frontend/docs/blocks.json``) совпадает с реестром блоков.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
Устарел — обновить: ``uv run python -m allautimize.tools.export_blocks ../frontend/docs/blocks.json``.
"""

import sys
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock

try:  # without .env the real settings do not load; the catalog does not need them
    import allautimize.core.settings  # noqa: F401
except Exception:
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.blocks.registry import default_registry  # noqa: E402
from allautimize.tools.export_blocks import SECTIONS, export_blocks, render  # noqa: E402

_FILE = Path(__file__).resolve().parents[2] / "frontend" / "docs" / "blocks.json"


class DocsBlocksTest(unittest.TestCase):
    def test_every_block_on_a_page(self) -> None:
        catalog = export_blocks(default_registry())
        listed = sum(len(s["blocks"]) for s in catalog["sections"])
        self.assertEqual(listed, catalog["count"])
        self.assertEqual([s["slug"] for s in catalog["sections"]], [s for s, _ in SECTIONS])
        self.assertTrue(all(s["blocks"] for s in catalog["sections"]))

    @unittest.skipUnless(_FILE.exists(), "нет фронта рядом (сборка бэкенда отдельно)")
    def test_file_is_fresh(self) -> None:
        self.assertEqual(
            _FILE.read_text(encoding="utf-8"),
            render(default_registry()),
            "frontend/docs/blocks.json устарел — выгрузите заново (см. docstring)",
        )


if __name__ == "__main__":
    unittest.main()
