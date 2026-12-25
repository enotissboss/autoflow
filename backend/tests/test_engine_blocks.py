"""Blocks of stage Д (ТЗ «блоки редактора»): outputs from settings, buttons, values between runs.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import sys
import types
import unittest
from typing import Any
from unittest.mock import AsyncMock, MagicMock

try:  # without .env the real settings do not load; the blocks do not need them here
    import allautimize.core.settings  # noqa: F401
except Exception:  # pragma: no cover - depends on the environment
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.blocks.ai.classify import pick_option  # noqa: E402
from allautimize.application.blocks.base import TriggerEvent, TriggerKind  # noqa: E402
from allautimize.application.blocks.conditions.switch import Switch  # noqa: E402
from allautimize.application.blocks.data.memory import Recall, Remember  # noqa: E402
from allautimize.application.blocks.graph import GraphValidator  # noqa: E402
from allautimize.application.blocks.registry import default_registry  # noqa: E402
from allautimize.application.blocks.telegram.buttons import (  # noqa: E402
    AskButtons,
    ButtonPressed,
    wait_callback,
)
from allautimize.application.models.app.graph import Graph  # noqa: E402

_CRED = "00000000-0000-4000-8000-000000000001"


class PortsFromSettingsTest(unittest.TestCase):
    def test_ports_for(self) -> None:
        ports = Switch().ports_for({"cases": ["Жалоба", "Вопрос"]})
        self.assertEqual([(p.id, p.title) for p in ports], [("case_1", "Жалоба"), ("case_2", "Вопрос"), ("other", "Другое")])
        self.assertEqual([p.id for p in Switch().ports_for({})], ["other"])

    def test_graph_validation_knows_the_ports(self) -> None:
        def graph(port: str) -> Graph:
            return Graph.model_validate(
                {
                    "nodes": [
                        {"id": "n1", "type": "condition.switch", "version": 1, "ui": {"x": 0, "y": 0},
                         "settings": {"value": "x", "cases": ["a", "b"]}},
                        {"id": "n2", "type": "data.random", "version": 1, "ui": {"x": 0, "y": 0}},
                    ],
                    "edges": [{"id": "e1", "source": "n1", "source_port": port, "target": "n2"}],
                }
            )  # fmt: skip

        validator = GraphValidator(default_registry())
        codes = lambda g: {i.type for i in validator.check_structure(g)}  # noqa: E731
        self.assertNotIn("graph.unknown_port", codes(graph("case_2")))
        self.assertIn("graph.unknown_port", codes(graph("case_3")))

    def test_switch(self) -> None:
        block = Switch()
        settings = block.parse_settings({"value": " вопрос ", "cases": ["Жалоба", "Вопрос"]})
        self.assertEqual(block.decide(settings).port, "case_2")
        other = block.parse_settings({"value": "привет", "cases": ["Жалоба"]})
        self.assertEqual(block.decide(other).port, "other")

    def test_pick_option(self) -> None:
        options = ["Жалоба", "Вопрос", "Заказ"]
        self.assertEqual(pick_option("«Заказ».", options), 2)
        self.assertEqual(pick_option("Это жалоба", options), 0)
        self.assertIsNone(pick_option("Другое", options))


def _callback(data: str, *, chat_id: int = 1, markup: Any = None) -> TriggerEvent:
    message: dict[str, Any] = {"message_id": 5, "chat": {"id": chat_id, "type": "group"}}
    if markup is not None:
        message["reply_markup"] = markup
    payload = {"id": "q1", "from": {"id": 7, "first_name": "Анна"}, "data": data, "message": message}
    return TriggerEvent(TriggerKind.TELEGRAM_CALLBACK, payload)


class ButtonsTest(unittest.IsolatedAsyncioTestCase):
    def settings(self) -> Any:
        return AskButtons().parse_settings(
            {"credential_id": _CRED, "chat_id": "1", "text": "Берём?", "buttons": ["Да", " Нет "], "wait_key": "run:n4"}
        )

    async def test_start_sends_the_buttons(self) -> None:
        bot = MagicMock(send_message=AsyncMock(return_value=5))
        ctx = MagicMock(telegram=AsyncMock(return_value=bot))
        await AskButtons().start(self.settings(), ctx)
        bot.send_message.assert_awaited_once_with(
            1, "Берём?", None, [("Да", wait_callback("run:n4", 0)), ("Нет", wait_callback("run:n4", 1))]
        )

    def test_press_of_this_question_only(self) -> None:
        block, settings = AskButtons(), self.settings()
        result = block.on_event(settings, _callback(wait_callback("run:n4", 1)))
        assert result is not None
        self.assertEqual((result.port, result.output.button, result.output.user.id), ("btn_2", "Нет", 7))
        self.assertIsNone(block.on_event(settings, _callback(wait_callback("other-run:n4", 1))))
        self.assertIsNone(block.on_event(settings, _callback(wait_callback("run:n4", 5))))
        self.assertEqual(block.on_timeout(settings).port, "timeout")

    def test_button_pressed_trigger(self) -> None:
        block = ButtonPressed()
        markup = {"inline_keyboard": [[{"text": "Принять", "callback_data": "b:0"}]]}
        settings = block.parse_settings({"credential_id": _CRED, "buttons": ["принять"]})
        out = block.matches(settings, _callback("b:0", markup=markup))
        assert out is not None
        self.assertEqual(out.button, "Принять")
        self.assertIsNone(block.matches(settings, _callback(wait_callback("run:n4", 0), markup=markup)))


class ValuesTest(unittest.IsolatedAsyncioTestCase):
    async def test_remember_and_recall(self) -> None:
        store = MagicMock(
            set=AsyncMock(side_effect=lambda k, v: v),
            add=AsyncMock(return_value="3"),
            get=AsyncMock(return_value=None),
        )
        ctx = MagicMock(values=AsyncMock(return_value=store))
        out = await Remember().run(Remember().parse_settings({"key": " счётчик ", "action": "add"}), ctx)
        store.add.assert_awaited_once_with("счётчик", 1.0)
        self.assertEqual(out.output.value, "3")
        await Remember().run(Remember().parse_settings({"key": "ответ", "value": "да"}), ctx)
        store.set.assert_awaited_once_with("ответ", "да")
        missing = await Recall().run(Recall().parse_settings({"key": "ответ", "default": "нет"}), ctx)
        self.assertEqual((missing.output.value, missing.output.found), ("нет", False))


if __name__ == "__main__":
    unittest.main()
