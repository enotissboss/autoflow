"""«ИИ: данные с фото» (TZ-controls, этап 2): поля с типами, тип скриншота, альбом одним запросом.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import asyncio
import base64
import sys
import types
import unittest
import uuid
from typing import Any
from unittest.mock import AsyncMock, MagicMock

try:  # without .env the real settings do not load; these tests do not need them
    import allautimize.core.settings  # noqa: F401
except Exception:
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    fake.settings.OPENROUTER.DEFAULT_MODEL = "openai/gpt-4o-mini"
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.blocks.ai.read_photo import (  # noqa: E402
    ReadPhoto,
    parse_answer,
    photo_ids,
)
from allautimize.application.blocks.base import AiReply, FatalError  # noqa: E402
from allautimize.application.blocks.graph import GraphValidator  # noqa: E402
from allautimize.application.blocks.registry import default_registry  # noqa: E402
from allautimize.application.clients.openrouter import data_url  # noqa: E402
from allautimize.application.models.app.graph import Graph  # noqa: E402

BLOCK = ReadPhoto()
FIELDS = [
    {"name": "Сумма", "kind": "number"},
    {"name": "Кошелёк", "kind": "text"},
    {"name": "Тест пройден", "kind": "bool", "required": False},
    {"name": "Суммы машинки", "kind": "numbers", "required": False},
]


def _settings(**values: Any) -> Any:
    return BLOCK.parse_settings(
        {
            "credential_id": str(uuid.uuid4()),
            "photos": ["p1"],
            "fields": FIELDS,
            "screen_types": ["отправка", "принятие"],
            **values,
        }
    )


class PhotosValueTest(unittest.TestCase):
    def test_forms_of_photos(self) -> None:
        self.assertEqual(photo_ids("p1"), ["p1"])
        self.assertEqual(photo_ids([{"file_id": "a"}, {"file_id": "b"}]), ["a", "b"])
        self.assertEqual(photo_ids({"file_id": "a", "width": 1}), ["a"])
        self.assertEqual(photo_ids(["a", "", None]), ["a"])
        with self.assertRaises(ValueError):
            photo_ids([42])

    def test_limits(self) -> None:
        with self.assertRaises(FatalError):
            _settings(photos=[f"p{i}" for i in range(11)])
        with self.assertRaises(FatalError):
            _settings(fields=[{"name": "Сумма"}, {"name": "сумма"}])


class ParseAnswerTest(unittest.TestCase):
    def test_typed_values(self) -> None:
        answer = """```json
        {"Сумма": "139 804,36 USDT", "Кошелёк": " TXyz…3NLdb ", "Тест пройден": "да",
         "Суммы машинки": ["1 000", 250.5, "x"], "screen_type": "Отправка", "confident": true}
        ```"""
        out = parse_answer(answer, _settings())
        self.assertEqual(out.field_1, 139804.36)
        self.assertEqual(out.field_2, "TXyz…3NLdb")
        self.assertIs(out.field_3, True)
        self.assertEqual(out.field_4, [1000.0, 250.5])
        self.assertEqual(out.values["Сумма"], 139804.36)
        self.assertEqual(out.screen_type, "отправка")
        self.assertTrue(out.recognized)
        self.assertEqual(out.missing, [])

    def test_not_recognized(self) -> None:
        unsure = parse_answer('{"Сумма": 100, "Кошелёк": "T1", "confident": false}', _settings())
        self.assertFalse(unsure.recognized)
        missing = parse_answer('{"Сумма": null, "Кошелёк": "T1", "screen_type": "чек"}', _settings())
        self.assertFalse(missing.recognized)
        self.assertEqual(missing.missing, ["Сумма"])
        self.assertEqual(missing.screen_type, "другое")  # not one of the listed ones
        with self.assertRaises(ValueError):
            parse_answer("Сумма 100", _settings())


class RunTest(unittest.TestCase):
    def _run(self, answers: list[str], photos: Any) -> tuple[Any, Any, Any]:
        ai = MagicMock(
            ask=AsyncMock(side_effect=[AiReply(text=a, model="m", tokens=1) for a in answers])
        )
        ctx = MagicMock(
            photo=AsyncMock(side_effect=lambda f: f.encode()), ai=AsyncMock(return_value=ai)
        )
        settings = _settings(photos=photos)
        return asyncio.run(BLOCK.run(settings, ctx)), ai, ctx

    def test_album_is_one_request(self) -> None:
        result, ai, ctx = self._run(
            ['{"Сумма": 5, "Кошелёк": "T1", "confident": true}'],
            [{"file_id": "a"}, {"file_id": "b"}, {"file_id": "c"}],
        )
        self.assertEqual(result.port, "recognized")
        self.assertEqual(ai.ask.await_count, 1)
        self.assertEqual(ai.ask.await_args.args[3], [b"a", b"b", b"c"])
        self.assertIn("Фото 3", ai.ask.await_args.args[2])
        self.assertIn('"Сумма": число', ai.ask.await_args.args[2])

    def test_not_json_is_asked_again(self) -> None:
        result, ai, _ = self._run(["не знаю", '{"Сумма": null, "Кошелёк": "T1"}'], "p1")
        self.assertEqual(ai.ask.await_count, 2)
        self.assertEqual(result.port, "not_recognized")
        with self.assertRaises(FatalError):
            self._run(["нет", "опять нет"], "p1")

    def test_history_keeps_no_data(self) -> None:
        result, _, _ = self._run(
            ['{"Сумма": 139804.36, "Кошелёк": "TXyz", "screen_type": "отправка"}'], "p1"
        )
        summary = BLOCK.history_output(result.output.model_dump(mode="json"))
        self.assertEqual(summary["screen_type"], "отправка")
        self.assertNotIn("TXyz", str(summary))
        self.assertEqual(summary["values"]["Кошелёк"], "<текст, 4 симв.>")


class SchemaTest(unittest.TestCase):
    def test_album_of_the_trigger_publishes(self) -> None:
        graph = {
            "schema_version": 1,
            "nodes": [
                {
                    "id": "n1",
                    "type": "telegram.message_received",
                    "version": 3,
                    "ui": {"x": 0, "y": 0},
                    "settings": {"credential_id": str(uuid.uuid4()), "albums": "join"},
                },
                {
                    "id": "n2",
                    "type": "ai.read_photo",
                    "version": 1,
                    "ui": {"x": 0, "y": 100},
                    "settings": {
                        "credential_id": str(uuid.uuid4()),
                        "photos": "{{ n1.photos }}",
                        "fields": [{"name": "Сумма", "kind": "number"}],
                    },
                },
            ],
            "edges": [{"id": "e1", "source": "n1", "source_port": "default", "target": "n2"}],
        }
        issues = GraphValidator(default_registry()).validate_graph(Graph.model_validate(graph))
        self.assertEqual([(i.type, i.msg) for i in issues], [])

    def test_form_schema(self) -> None:
        schema = BLOCK.settings_schema()
        self.assertEqual(schema["properties"]["photos"]["type"], "string")
        self.assertTrue(schema["properties"]["photos"]["x-template"])
        field = schema["properties"]["fields"]["items"]["properties"]
        self.assertEqual([o["const"] for o in field["kind"]["oneOf"]], ["number", "text", "bool", "numbers"])


class DataUrlTest(unittest.TestCase):
    def test_type_by_bytes(self) -> None:
        self.assertTrue(data_url(b"\xff\xd8\xff").startswith("data:image/jpeg;base64,"))
        self.assertTrue(data_url(b"\x89PNG\r\n").startswith("data:image/png;base64,"))
        webp = b"RIFF\x00\x00\x00\x00WEBPVP8 "
        self.assertTrue(data_url(webp).startswith("data:image/webp;base64,"))
        self.assertEqual(base64.b64decode(data_url(b"abc").split(",")[1]), b"abc")


if __name__ == "__main__":
    unittest.main()
