"""Conditions of stage Б (ТЗ «блоки редактора»), trigger v3 and the check before a run.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import sys
import types
import unittest
from datetime import UTC, datetime
from typing import Any
from unittest.mock import MagicMock

try:  # without .env the real settings do not load; the blocks do not need them here
    import allautimize.core.settings  # noqa: F401
except Exception:  # pragma: no cover - depends on the environment
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.blocks.base import FatalError, TriggerEvent, TriggerKind  # noqa: E402
from allautimize.application.blocks.conditions.base import parse_number  # noqa: E402
from allautimize.application.blocks.conditions.boolean import CheckBoolean  # noqa: E402
from allautimize.application.blocks.conditions.message_content import MessageContent  # noqa: E402
from allautimize.application.blocks.conditions.number import CompareNumber  # noqa: E402
from allautimize.application.blocks.conditions.text import CompareText  # noqa: E402
from allautimize.application.blocks.conditions.time_window import TimeWindow  # noqa: E402
from allautimize.application.blocks.registry import default_registry  # noqa: E402
from allautimize.application.blocks.telegram.message_received import (  # noqa: E402
    MessageReceivedV3,
)
from allautimize.application.blocks.telegram.send_message import _message_id  # noqa: E402
from allautimize.application.executor.trigger_gate import TriggerGate  # noqa: E402
from allautimize.application.models.app.graph import Graph  # noqa: E402

_CRED = "00000000-0000-4000-8000-000000000001"


def port(block: Any, **settings: Any) -> str:
    return str(block.decide(block.parse_settings(settings)).port)


class CompareTextTest(unittest.TestCase):
    def test_operators(self) -> None:
        b = CompareText()
        self.assertEqual(port(b, value="Help SOS", operator="contains", expected="sos"), "true")
        self.assertEqual(
            port(b, value="Help SOS", operator="contains", expected="sos", case_sensitive=True),
            "false",
        )
        self.assertEqual(port(b, value=" да ", operator="equals", expected="Да"), "true")
        self.assertEqual(port(b, value="заказ 12", operator="starts_with", expected="заказ"), "true")
        self.assertEqual(port(b, value="file.pdf", operator="ends_with", expected=".PDF"), "true")
        self.assertEqual(port(b, value="  ", operator="empty"), "true")
        self.assertEqual(port(b, value="x", operator="not_empty"), "true")
        self.assertEqual(
            port(b, value="Вопрос", operator="one_of", expected="жалоба, вопрос\nзаказ"), "true"
        )

    def test_unknown_operator(self) -> None:
        with self.assertRaises(FatalError):
            CompareText().parse_settings({"operator": "regex"})


class OtherConditionsTest(unittest.TestCase):
    def test_message_content(self) -> None:
        b = MessageContent()
        self.assertEqual(port(b, expected="photo", photo="AgAC", text=""), "true")
        self.assertEqual(port(b, expected="photo_with_caption", photo="AgAC", text=""), "false")
        self.assertEqual(port(b, expected="text", photo="", text="hi"), "true")
        self.assertEqual(port(b, expected="text", photo="AgAC", text="hi"), "false")

    def test_number(self) -> None:
        b = CompareNumber()
        self.assertEqual(port(b, value="1 200,50", operator="gt", number="1000"), "true")
        self.assertEqual(port(b, value=5, operator="between", number="10", number_to="1"), "true")
        self.assertEqual(port(b, value="3", operator="eq", number="3.0"), "true")
        with self.assertRaises(FatalError):
            port(b, value="много", operator="gt", number="1")
        self.assertEqual(parse_number(" 7 ", "x"), 7.0)

    def test_boolean(self) -> None:
        b = CheckBoolean()
        self.assertEqual(port(b, value=True), "true")
        self.assertEqual(port(b, value="нет"), "false")
        self.assertEqual(port(b, value=""), "false")
        with self.assertRaises(FatalError):
            port(b, value="может быть")

    def test_time_window(self) -> None:
        # 2026-10-23 is a Friday; 07:30 UTC = 10:30 in Moscow.
        friday = TimeWindow(now=lambda: datetime(2026, 10, 23, 7, 30, tzinfo=UTC))
        self.assertEqual(port(friday), "true")
        self.assertEqual(port(friday, weekdays=[6, 7]), "false")
        # Saturday 01:00 Moscow, window 22:00–06:00 from Friday.
        night = TimeWindow(now=lambda: datetime(2026, 10, 23, 22, 0, tzinfo=UTC))
        self.assertEqual(port(night, start="22:00", end="06:00", weekdays=[5]), "true")
        self.assertEqual(port(night, start="22:00", end="06:00", weekdays=[6]), "false")


def _message(chat_id: int, text: str = "hi", photo: bool = False) -> TriggerEvent:
    payload: dict[str, Any] = {"message_id": 1, "date": 1, "chat": {"id": chat_id, "type": "group"}}
    if photo:
        payload["photo"] = [{"file_id": "AgAC", "file_unique_id": "u", "width": 10, "height": 10}]
        payload["caption"] = text
    else:
        payload["text"] = text
    return TriggerEvent(TriggerKind.TELEGRAM_MESSAGE, payload)


class TriggerV3Test(unittest.TestCase):
    def test_any_message_of_chosen_chats(self) -> None:
        block = MessageReceivedV3()
        settings = block.parse_settings({"credential_id": _CRED, "exclude_chat_ids": [5]})
        output = block.matches(settings, _message(1, "фото", photo=True))
        assert output is not None
        self.assertTrue(output.has_photo)
        self.assertEqual(output.text, "фото")
        self.assertIsNone(block.matches(settings, _message(5)))

    def test_reply_to_message_id(self) -> None:
        self.assertIsNone(_message_id(" "))
        self.assertEqual(_message_id("42"), 42)
        with self.assertRaises(FatalError):
            _message_id("abc")


def _graph(after_false: bool = False, action_first: bool = False) -> Graph:
    nodes: list[dict[str, Any]] = [
        {"id": "n1", "type": "telegram.message_received", "version": 3, "ui": {"x": 0, "y": 0},
         "settings": {"credential_id": _CRED}},
        {"id": "n2", "type": "condition.text", "version": 1, "ui": {"x": 0, "y": 0},
         "settings": {"value": "{{ n1.text }}", "operator": "contains", "expected": "sos"}},
        {"id": "n3", "type": "telegram.send_message", "version": 1, "ui": {"x": 0, "y": 0},
         "settings": {"credential_id": _CRED, "chat_id": "1", "text": "x"}},
    ]  # fmt: skip
    edges = [
        {"id": "e1", "source": "n1", "target": "n3" if action_first else "n2"},
        {"id": "e2", "source": "n2", "source_port": "true", "target": "n3"},
    ]
    if after_false:
        edges.append({"id": "e3", "source": "n2", "source_port": "false", "target": "n3"})
    return Graph.model_validate({"nodes": nodes, "edges": edges})


class TriggerGateTest(unittest.TestCase):
    def test_no_run_when_condition_leads_nowhere(self) -> None:
        gate = TriggerGate.build(_graph(), "n1", default_registry())
        assert gate is not None
        self.assertTrue(gate.passes({"text": "SOS!"}))
        self.assertFalse(gate.passes({"text": "привет"}))

    def test_both_outputs_connected(self) -> None:
        gate = TriggerGate.build(_graph(after_false=True), "n1", default_registry())
        assert gate is not None
        self.assertTrue(gate.passes({"text": "привет"}))

    def test_no_gate_when_an_action_follows_the_trigger(self) -> None:
        self.assertIsNone(TriggerGate.build(_graph(action_first=True), "n1", default_registry()))

    def test_error_means_run(self) -> None:
        gate = TriggerGate.build(_graph(), "n1", default_registry())
        assert gate is not None
        self.assertTrue(gate.passes({}))  # no «text» in the output: let the run show the error


if __name__ == "__main__":
    unittest.main()
