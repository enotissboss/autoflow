"""Обработка по элементам (TZ-controls, этап 5): «HTTP-запрос по списку», «Сообщения по списку»,
«Вопросы с кнопками по списку» и ожидание, которое собирает ответы.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import asyncio
import json
import sys
import types
import unittest
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

try:  # without .env the real settings do not load; these tests do not need them
    import allautimize.core.settings  # noqa: F401
except Exception:
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.blocks.base import (  # noqa: E402
    TIMEOUT_PORT,
    FatalError,
    HttpReply,
    RetryableError,
    TriggerEvent,
    TriggerKind,
)
from allautimize.application.blocks.registry import default_registry  # noqa: E402
from allautimize.application.blocks.telegram.buttons import question_callback  # noqa: E402
from allautimize.application.executor.wait_resolver import WaitResolver  # noqa: E402
from allautimize.application.models.db.waits import Wait  # noqa: E402

REGISTRY = default_registry()
WALLETS = [{"address": "TA", "sum": 10}, {"address": "TB", "sum": 20}, {"address": "TC", "sum": 5}]
BOT = str(uuid4())


def _reply(status: int, body: Any) -> HttpReply:
    return HttpReply(status=status, content=json.dumps(body).encode())


class HttpEachTest(unittest.TestCase):
    def setUp(self) -> None:
        self.calls: list[tuple[str, Any, Any]] = []
        self.replies: dict[str, list[Any]] = {}

        async def request(method: str, url: str, **kwargs: Any) -> HttpReply:
            self.calls.append((url, kwargs["params"], kwargs["content"]))
            answer = self.replies[url].pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

        http = MagicMock(request=AsyncMock(side_effect=request))
        self.ctx = MagicMock(http=AsyncMock(return_value=http))

    def _run(self, **settings: Any) -> Any:
        block = REGISTRY.get("http.request_each", 1)
        base = {"items": WALLETS, "url": "https://api.test/{{ item.address }}", "pause_ms": 0}
        parsed = block.parse_settings({**base, **settings})
        with patch("asyncio.sleep", AsyncMock()):
            return asyncio.run(block.run(parsed, self.ctx))

    def test_request_per_element(self) -> None:
        for name in ("TA", "TB", "TC"):
            self.replies[f"https://api.test/{name}"] = [_reply(200, {"risk": name == "TB"})]
        result = self._run(
            method="POST",
            params=[{"name": "n", "value": "{{ index }}"}],
            body_type="json_fields",
            fields=[{"name": "amount", "value": "{{ item.sum }}"}],
        )
        self.assertEqual(result.port, "default")
        out = result.output
        self.assertEqual((out.ok_count, out.failed_count, out.total), (3, 0, 3))
        self.assertEqual(out.results[1].body, {"risk": True})
        self.assertEqual(out.results[1].item, WALLETS[1])
        self.assertEqual(self.calls[1][1], [("n", "2")])
        self.assertEqual(json.loads(self.calls[1][2]), {"amount": 20})  # a number stays a number

    def test_errors_go_on_and_repeat_once(self) -> None:
        self.replies = {
            "https://api.test/TA": [_reply(503, {}), _reply(200, {"ok": 1})],  # GET: repeated
            "https://api.test/TB": [_reply(404, {"e": "нет"})],
            "https://api.test/TC": [RetryableError("Нет ответа"), RetryableError("Нет ответа")],
        }
        result = self._run()
        self.assertEqual(result.port, "error")
        out = result.output
        self.assertEqual([r.ok for r in out.results], [True, False, False])
        self.assertEqual(out.results[1].status, 404)
        self.assertIn("404", out.results[1].error)
        self.assertEqual(out.results[2].error, "Нет ответа")

    def test_fail_stops_and_names_element(self) -> None:
        self.replies = {"https://api.test/TA": [_reply(400, {})]}
        with self.assertRaises(FatalError) as caught:
            self._run(on_error="fail")
        self.assertTrue(caught.exception.message.startswith("Элемент 1:"))

    def test_missing_field_and_limit(self) -> None:
        self.replies = {}
        out = self._run(url="https://api.test/{{ item.nope }}", items=[{"a": 1}]).output
        self.assertIn("item.nope", out.results[0].error)
        with self.assertRaises(FatalError):
            self._run(items=list(range(201)))


class SendEachTest(unittest.TestCase):
    def test_messages_and_errors(self) -> None:
        bot = MagicMock(send_message=AsyncMock(side_effect=[11, FatalError("chat not found"), 13]))
        ctx = MagicMock(telegram=AsyncMock(return_value=bot))
        block = REGISTRY.get("telegram.send_each", 1)
        items = [{"chat": "-100"}, {"chat": "-200"}, {"chat": "-300"}]
        settings = block.parse_settings(
            {
                "credential_id": BOT,
                "items": items,
                "chat_id": "{{ item.chat }}",
                "text": "{{ index }}. оплата",
                "thread_id": "7",
                "pause_ms": 0,
            }
        )
        result = asyncio.run(block.run(settings, ctx))
        self.assertEqual(result.port, "error")
        self.assertEqual(
            [(r.ok, r.message_id) for r in result.output.results], [(True, 11), (False, 0), (True, 13)]
        )
        first = bot.send_message.await_args_list[0]
        self.assertEqual(first.args[:2], (-100, "1. оплата"))
        self.assertEqual(first.kwargs, {"thread_id": 7})


class AskEachTest(unittest.TestCase):
    KEY = "run:n5"

    def setUp(self) -> None:
        self.block = REGISTRY.get("telegram.ask_each", 1)
        self.settings = self.block.parse_settings(
            {
                "credential_id": BOT,
                "items": WALLETS,
                "chat_id": "-100",
                "text": "Оплата {{ item.address }}?",
                "buttons": ["Да", "Нет"],
                "wait_key": self.KEY,
                "pause_ms": 0,
            }
        )

    def _press(self, question: int, button: int, user: int = 5) -> TriggerEvent:
        data = question_callback(self.KEY, question, button)
        return TriggerEvent(TriggerKind.TELEGRAM_CALLBACK, {"data": data, "from": {"id": user}})

    def test_start_sends_a_question_per_element(self) -> None:
        bot = MagicMock(send_message=AsyncMock(return_value=1))
        ctx = MagicMock(telegram=AsyncMock(return_value=bot))
        asyncio.run(self.block.start(self.settings, ctx))
        calls = bot.send_message.await_args_list
        self.assertEqual(len(calls), 3)
        self.assertEqual(calls[1].args[1], "Оплата TB?")
        self.assertEqual(calls[1].args[3][1], ("Нет", question_callback(self.KEY, 2, 1)))

    def test_answers_until_all(self) -> None:
        self.assertIsNone(self.block.on_event(self.settings, self._press(1, 0)))
        self.assertEqual(self.block.on_answer(self.settings, self._press(2, 1))[0], "2")
        self.assertIsNone(self.block.on_answer(self.settings, self._press(4, 0)))  # no such
        other = TriggerEvent(
            TriggerKind.TELEGRAM_CALLBACK, {"data": question_callback("other", 1, 0)}
        )
        self.assertIsNone(self.block.on_answer(self.settings, other))
        answers = {
            q: self.block.on_answer(self.settings, self._press(int(q), b))[1]
            for q, b in (("1", 0), ("2", 1))
        }
        self.assertIsNone(self.block.on_answers(self.settings, answers, timed_out=False))
        late = self.block.on_answers(self.settings, answers, timed_out=True)
        self.assertEqual(late.port, TIMEOUT_PORT)
        self.assertEqual(late.output.answered_count, 2)
        answers["3"] = self.block.on_answer(self.settings, self._press(3, 0, user=9))[1]
        done = self.block.on_answers(self.settings, answers, timed_out=False)
        self.assertEqual(done.port, "done")
        out = done.output.answers
        self.assertEqual([(a.button, a.button_number) for a in out], [("Да", 1), ("Нет", 2), ("Да", 1)])
        self.assertEqual((out[2].user.id, out[2].item), (9, WALLETS[2]))

    def test_empty_list_fails(self) -> None:
        settings = self.settings.model_copy(update={"items": []})
        with self.assertRaises(FatalError):
            asyncio.run(self.block.start(settings, MagicMock()))


class ResolverAnswerTest(unittest.TestCase):
    def test_collects_and_resolves_on_last(self) -> None:
        stored: dict[str, Any] = {}

        async def add_answer(wait_id: Any, key: str, answer: Any) -> Any:
            if key in stored:
                return None
            stored[key] = answer
            return dict(stored)

        waits = MagicMock(add_answer=AsyncMock(side_effect=add_answer))
        waits.resolve = AsyncMock(return_value=uuid4())
        resolver = WaitResolver(waits, MagicMock(publish=AsyncMock()), REGISTRY)
        key = "run:n5"
        wait = Wait.model_validate(
            {
                "id": uuid4(),
                "execution_id": uuid4(),
                "node_id": "n5",
                "block_type": "telegram.ask_each",
                "block_version": 1,
                "settings": {
                    "credential_id": BOT,
                    "items": ["a", "b"],
                    "chat_id": "-1",
                    "text": "{{ item }}?",
                    "buttons": ["Да"],
                    "wait_key": key,
                },
                "kind": "telegram_callback",
                "credential_id": BOT,
                "owner_id": uuid4(),
                "deadline": "2030-01-01T00:00:00Z",
                "created_at": "2030-01-01T00:00:00Z",
            }
        )

        def press(question: int) -> TriggerEvent:
            data = question_callback(key, question, 0)
            return TriggerEvent(TriggerKind.TELEGRAM_CALLBACK, {"data": data, "from": {"id": 1}})

        self.assertFalse(asyncio.run(resolver.answer(wait, press(1))))
        self.assertFalse(asyncio.run(resolver.answer(wait, press(1))))  # a second press: kept 1st
        self.assertTrue(asyncio.run(resolver.answer(wait, press(2))))
        port = waits.resolve.await_args.args[1]
        output = waits.resolve.await_args.args[2]
        self.assertEqual((port, output["answered_count"]), ("done", 2))

    def test_timeout_with_answers(self) -> None:
        waits = MagicMock(resolve=AsyncMock(return_value=None))
        resolver = WaitResolver(waits, MagicMock(), REGISTRY)
        wait = MagicMock(
            block_type="telegram.ask_each",
            block_version=1,
            progress={"2": {"button": 0, "user": {"id": 3}}},
            settings={
                "credential_id": BOT,
                "items": ["a", "b"],
                "chat_id": "-1",
                "text": "?",
                "buttons": ["Да"],
                "wait_key": "k",
            },
        )
        asyncio.run(resolver.timeout(wait))
        port, output = waits.resolve.await_args.args[1:3]
        self.assertEqual(port, TIMEOUT_PORT)
        self.assertEqual([a["answered"] for a in output["answers"]], [False, True])


if __name__ == "__main__":
    unittest.main()
