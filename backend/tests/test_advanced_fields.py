"""Редкие поля блоков (``advanced_fields``): форма прячет их за «+ Добавить параметр».

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import sys
import types
import unittest
from unittest.mock import MagicMock

try:  # without .env the real settings do not load; the catalog does not need them
    import allautimize.core.settings  # noqa: F401
except Exception:
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.blocks.registry import default_registry  # noqa: E402

REGISTRY = default_registry()


class AdvancedFieldsTest(unittest.TestCase):
    def test_advanced_fields_are_optional_settings(self) -> None:
        # Обязательное поле за кнопкой пользователь не увидит — схема не заполнится.
        for block in REGISTRY.all():
            with self.subTest(block=f"{block.type} v{block.version}"):
                schema = block.settings_schema()
                properties = schema.get("properties", {})
                self.assertEqual(sorted(block.advanced_fields - properties.keys()), [])
                required = set(schema.get("required", []))
                self.assertEqual(sorted(block.advanced_fields & required), [])

    def test_schema_marks_advanced_fields(self) -> None:
        block = REGISTRY.get("telegram.send_message", 1)
        assert block is not None
        properties = block.settings_schema()["properties"]
        self.assertTrue(properties["thread_id"]["x-advanced"])
        self.assertNotIn("x-advanced", properties["text"])
        # Флаг ставится в копию: у другого блока с тем же полем его нет.
        photo = REGISTRY.get("telegram.send_photo", 1)
        assert photo is not None
        self.assertNotIn("x-advanced", photo.settings_schema()["properties"]["caption"])


if __name__ == "__main__":
    unittest.main()
