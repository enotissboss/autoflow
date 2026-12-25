"""«Помощь ИИ» (ТЗ «удобство», п. 6): каталог блоков, разбор ответа модели, проверка схемы.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import json
import sys
import types
import unittest
from unittest.mock import MagicMock

try:  # without .env the real settings do not load; the prompt does not need them
    import allautimize.core.settings  # noqa: F401
except Exception:
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.blocks.graph import GraphValidator  # noqa: E402
from allautimize.application.blocks.registry import default_registry  # noqa: E402
from allautimize.application.services.assistant import _document_text  # noqa: E402
from allautimize.application.services.assistant_prompt import (  # noqa: E402
    block_catalog,
    check_graph,
    split_reply,
    system_prompt,
)

_MINE = "22222222-2222-2222-2222-222222222222"


class AssistantPromptTest(unittest.TestCase):
    def setUp(self) -> None:
        self.validator = GraphValidator(default_registry())
        registry = self.validator.registry
        self.trigger = next(b for b in registry.all() if registry.is_trigger(b.type, b.version))
        self.send = next(b for b in registry.all() if b.type == "telegram.send_message")

    def _graph(self, credential_id: str) -> dict:
        return {
            "schema_version": 1,
            "nodes": [
                {"id": "n1", "type": self.trigger.type, "version": self.trigger.version,
                 "ui": {"x": 0, "y": 0}, "settings": {}},
                {"id": "n2", "type": self.send.type, "version": self.send.version,
                 "ui": {"x": 0, "y": 140},
                 "settings": {"credential_id": credential_id, "chat_id": 5, "text": "hi"}},
            ],
            "edges": [{"id": "e1", "source": "n1", "source_port": "default", "target": "n2"}],
        }  # fmt: skip

    def test_catalog_and_prompt(self) -> None:
        catalog = block_catalog(self.validator.registry)
        self.assertIn(self.send.type, catalog)
        self.assertIn("ТРИГГЕР", catalog)
        creds = [{"id": _MINE, "type": "telegram_bot", "name": "Бот"}]
        prompt = system_prompt(self.validator.registry, {"nodes": []}, [], creds)
        self.assertIn(_MINE, prompt)
        self.assertIn("{{ n1.text }}", prompt)
        self.assertNotIn("sk-or-", prompt)  # no secret of a credential, only its id and name

    def test_split_reply(self) -> None:
        text, graph = split_reply('Готово.\n```json\n{"nodes": []}\n```')
        self.assertEqual((text, graph), ("Готово.", {"nodes": []}))
        self.assertEqual(split_reply("Просто совет."), ("Просто совет.", None))
        self.assertEqual(split_reply("Текст\n```json\n{сломано"), ("Текст", None))

    def test_foreign_credentials_removed(self) -> None:
        foreign = "11111111-1111-1111-1111-111111111111"
        graph, issues = check_graph(self.validator, self._graph(foreign), {_MINE})
        assert graph is not None
        self.assertNotIn("credential_id", graph["nodes"][1]["settings"])
        self.assertEqual(issues, [])
        graph, _ = check_graph(self.validator, self._graph(_MINE), {_MINE})
        assert graph is not None
        self.assertEqual(graph["nodes"][1]["settings"]["credential_id"], _MINE)

    def test_broken_graph(self) -> None:
        graph, issues = check_graph(self.validator, {"nodes": "нет"}, set())
        self.assertIsNone(graph)
        self.assertTrue(issues)
        unknown = {"nodes": [{"id": "n1", "type": "nope", "version": 1, "ui": {"x": 0, "y": 0}}]}
        graph, issues = check_graph(self.validator, unknown, set())
        self.assertIsNotNone(graph)
        self.assertTrue(issues)

    def test_documents(self) -> None:
        self.assertEqual(_document_text("a.csv", "text/csv", "a,b".encode()), "a,b")
        self.assertEqual(json.loads(_document_text("x.json", "", b'{"a": 1}')), {"a": 1})
        with self.assertRaises(ValueError):
            _document_text("a.exe", "application/octet-stream", b"MZ")
        with self.assertRaises(ValueError):
            _document_text("a.pdf", "application/pdf", b"not a pdf")


if __name__ == "__main__":
    unittest.main()
