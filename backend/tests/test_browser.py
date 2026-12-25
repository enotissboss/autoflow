"""«Действия на сайте»: settings, the output and the ports, hidden values in the history,
screenshots of a run (Redis, ``ctx.photo``, «Отправить фото», «Запрос к ИИ») and the checking proxy.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
The browser itself is a fake here; Chromium is tested in ``test_browser_runner.py``.
"""

import asyncio
import sys
import types
import unittest
from typing import Any
from unittest.mock import MagicMock
from uuid import UUID, uuid4

try:  # without .env the real settings do not load; the blocks do not need them here
    import allautimize.core.settings  # noqa: F401
except Exception:  # pragma: no cover - depends on the environment
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.blocks.ai.ask import PHOTO_NEEDS_BOT, AskAi  # noqa: E402
from allautimize.application.blocks.base import FatalError  # noqa: E402
from allautimize.application.blocks.browser.actions import (  # noqa: E402
    ERROR_PORT,
    HIDDEN,
    BrowserActions,
)
from allautimize.application.blocks.registry import default_registry  # noqa: E402
from allautimize.application.blocks.telegram.send_photo import SendPhoto  # noqa: E402
from allautimize.application.browser.proxy import BLOCKED, EgressProxy  # noqa: E402
from allautimize.application.executor.context import RunContext  # noqa: E402
from allautimize.application.models.app.browser import (  # noqa: E402
    BrowserOutcome,
    BrowserStep,
    StepKind,
    is_screenshot,
)
from allautimize.application.models.app.graph import DEFAULT_PORT  # noqa: E402
from allautimize.application.repositories.redis.screenshots import (  # noqa: E402
    ScreenshotStore,
    shot_run,
)

OPEN = {"kind": "open", "url": "https://example.com"}


class FakeRedis:
    """The few Redis commands of :class:`ScreenshotStore`."""

    def __init__(self) -> None:
        self.data: dict[str, Any] = {}
        self.ttl: dict[str, int] = {}

    async def incr(self, key: str) -> int:
        self.data[key] = int(self.data.get(key, 0)) + 1
        return int(self.data[key])

    async def expire(self, key: str, ttl: int) -> None:
        self.ttl[key] = ttl

    async def set(self, key: str, value: Any, ex: int) -> None:
        self.data[key], self.ttl[key] = value, ex

    async def get(self, key: str) -> Any:
        return self.data.get(key)

    async def scan_iter(self, match: str) -> Any:
        prefix = match.rstrip("*")
        for key in list(self.data):
            if key.startswith(prefix):
                yield key

    async def delete(self, *keys: str) -> None:
        for key in keys:
            self.data.pop(key, None)


class FakeBrowser:
    def __init__(self, outcome: BrowserOutcome) -> None:
        self.outcome = outcome
        self.steps: list[BrowserStep] = []
        self.error_screenshot: bool | None = None

    async def run(self, steps: list[BrowserStep], error_screenshot: bool) -> BrowserOutcome:
        self.steps, self.error_screenshot = steps, error_screenshot
        return self.outcome


class FakeContext:
    def __init__(self, browser: FakeBrowser | None = None) -> None:
        self.browser_ = browser
        self.photos: list[str] = []

    async def browser(self) -> FakeBrowser:
        assert self.browser_ is not None
        return self.browser_

    async def photo(self, photo: str) -> bytes:
        self.photos.append(photo)
        return b"jpeg"


class FakeBot:
    def __init__(self) -> None:
        self.sent: list[Any] = []

    async def send_photo(self, chat_id: Any, photo: Any, caption: str = "") -> int:
        self.sent.append(photo)
        return 7


def run(coro: Any) -> Any:
    return asyncio.run(coro)


class SettingsTest(unittest.TestCase):
    def setUp(self) -> None:
        self.block = BrowserActions()

    def test_registered(self) -> None:
        self.assertIs(type(default_registry().get("browser.actions", 1)), BrowserActions)

    def test_first_step_opens_a_page(self) -> None:
        with self.assertRaises(FatalError) as caught:
            self.block.parse_settings({"steps": [{"kind": "click", "text": "Войти"}]})
        self.assertIn("Перейти на страницу", caught.exception.message)

    def test_required_fields_of_kinds(self) -> None:
        for step, error in (
            ({"kind": "open", "url": ""}, "укажите адрес"),
            ({"kind": "open", "url": "example.com"}, "http://"),
            ({"kind": "click", "text": " "}, "надпись"),
        ):
            with self.subTest(step=step), self.assertRaises(FatalError) as caught:
                self.block.parse_settings({"steps": [OPEN, step]})
            self.assertIn(error, caught.exception.message)

    def test_template_address_is_allowed_before_templates(self) -> None:
        parsed = self.block.parse_settings({"steps": [{"kind": "open", "url": "{{ n1.text }}"}]})
        self.assertEqual(parsed.steps[0].url, "{{ n1.text }}")

    def test_only_web_addresses(self) -> None:
        # «{{» без шаблона и адрес, подставленный шаблоном при запуске, проверяются как обычные.
        for url in (
            "file:///proc/self/environ#{{",
            "file:///etc/passwd",
            "chrome://version",
            "data:text/html,<b>x</b>",
            "view-source:https://example.com",
        ):
            with self.subTest(url=url), self.assertRaises(FatalError) as caught:
                self.block.parse_settings({"steps": [{"kind": "open", "url": url}]})
            self.assertIn("http://", caught.exception.message)

    def test_limits(self) -> None:
        waits = [{"kind": "wait", "seconds": 200}, {"kind": "wait", "seconds": 101}]
        with self.assertRaises(FatalError):
            self.block.parse_settings({"steps": [OPEN, *waits]})
        shots = [{"kind": "screenshot"}] * 4
        with self.assertRaises(FatalError):
            self.block.parse_settings({"steps": [OPEN, *shots]})
        with self.assertRaises(FatalError):
            self.block.parse_settings({"steps": [OPEN] * 31})

    def test_schema_shows_fields_by_kind(self) -> None:
        step = self.block.settings_schema()["properties"]["steps"]["items"]["properties"]
        self.assertEqual(step["text"]["x-show-if"], {"kind": "click"})
        self.assertTrue(step["value"]["x-template"])
        self.assertNotIn("x-show-if", step["kind"])

    def test_hidden_value_in_history(self) -> None:
        settings = {
            "steps": [
                OPEN,
                {"kind": "type", "field": "Пароль", "value": "secret", "hide": True},
                {"kind": "type", "field": "Логин", "value": "anna"},
            ]
        }
        shown = self.block.history_input(settings)
        self.assertEqual(shown["steps"][1]["value"], HIDDEN)
        self.assertEqual(shown["steps"][2]["value"], "anna")
        self.assertEqual(settings["steps"][1]["value"], "secret")  # the settings are not changed


class RunTest(unittest.TestCase):
    def setUp(self) -> None:
        self.block = BrowserActions()

    def settings(self, **extra: Any) -> Any:
        return self.block.parse_settings(
            {
                "steps": [
                    {"kind": "open", "url": " https://example.com "},
                    {"kind": "click", "text": "Войти", "seconds": 9},
                    {"kind": "wait", "seconds": 2},
                    {"kind": "screenshot", "full_page": True},
                ],
                **extra,
            }
        )

    def test_success(self) -> None:
        outcome = BrowserOutcome(ok=True, url="https://example.com/", text="Привет", screenshots=["a", "b"])
        browser = FakeBrowser(outcome)
        result = run(self.block.run(self.settings(), FakeContext(browser)))  # type: ignore[arg-type]
        self.assertEqual(result.port, DEFAULT_PORT)
        self.assertEqual(result.output.screenshot, "b")
        self.assertEqual(result.output.screenshots, ["a", "b"])
        self.assertEqual(browser.steps[0].url, "https://example.com")
        self.assertEqual(browser.steps[1].kind, StepKind.CLICK)
        self.assertEqual(browser.steps[1].seconds, 0)  # a field of another kind is not sent
        self.assertEqual(browser.steps[2].seconds, 2)
        self.assertTrue(browser.error_screenshot)

    def test_failure_goes_to_error_port(self) -> None:
        outcome = BrowserOutcome(
            ok=False, failed_step=2, error="Шаг 2: на странице нет надписи «Войти»", error_screenshot="e"
        )
        result = run(self.block.run(self.settings(), FakeContext(FakeBrowser(outcome))))  # type: ignore[arg-type]
        self.assertEqual(result.port, ERROR_PORT)
        self.assertFalse(result.output.ok)
        self.assertEqual(result.output.failed_step, 2)
        self.assertEqual(result.output.error_screenshot, "e")

    def test_failure_stops_the_run_if_asked(self) -> None:
        outcome = BrowserOutcome(ok=False, failed_step=2, error="Шаг 2: нет надписи")
        with self.assertRaises(FatalError) as caught:
            run(self.block.run(self.settings(on_error="fail"), FakeContext(FakeBrowser(outcome))))  # type: ignore[arg-type]
        self.assertEqual(caught.exception.message, "Шаг 2: нет надписи")


class ScreenshotTest(unittest.TestCase):
    def test_references(self) -> None:
        run_id = uuid4()
        self.assertEqual(shot_run(f"shot:{run_id}:3"), run_id)
        self.assertIsNone(shot_run("AgACAgIAAxkBAAI"))
        self.assertIsNone(shot_run("shot:not-a-run:1"))
        self.assertTrue(is_screenshot("{{ n2.screenshot }}"))
        self.assertTrue(is_screenshot("{{n2.error_screenshot}}"))
        self.assertTrue(is_screenshot("{{ n2.screenshots.0 }}"))
        self.assertTrue(is_screenshot(f"shot:{run_id}:1"))
        self.assertFalse(is_screenshot("{{ n1.photo.file_id }}"))

    def test_store_keeps_and_drops_by_run(self) -> None:
        redis = FakeRedis()
        store = ScreenshotStore(redis)
        mine, other = uuid4(), uuid4()

        async def scenario() -> None:
            first = await store.put(mine, b"1", 3600)
            second = await store.put(mine, b"2", 3600)
            foreign = await store.put(other, b"3", 3600)
            self.assertEqual([first, second], [f"shot:{mine}:1", f"shot:{mine}:2"])
            self.assertEqual(redis.ttl[first], 3600)
            self.assertEqual(await store.get(second), b"2")
            await store.drop(mine)
            self.assertIsNone(await store.get(first))
            self.assertFalse([k for k in redis.data if k.startswith(f"shot:{mine}")])
            self.assertEqual(await store.get(foreign), b"3")

        run(scenario())

    def context(self, store: ScreenshotStore, run_id: UUID) -> RunContext:
        execution = MagicMock(id=run_id, automation_id=uuid4(), is_test=False, trigger_payload={})
        return RunContext(
            execution, uuid4(), *([MagicMock()] * 8), [], shots=store  # type: ignore[arg-type]
        )

    def test_photo_of_this_run_only(self) -> None:
        store = ScreenshotStore(FakeRedis())
        mine, other = uuid4(), uuid4()

        async def scenario() -> None:
            ref = await store.put(mine, b"jpeg", 3600)
            foreign = await store.put(other, b"x", 3600)
            ctx = self.context(store, mine)
            self.assertEqual(await ctx.photo(ref), b"jpeg")
            with self.assertRaises(FatalError) as caught:
                await ctx.photo(foreign)
            self.assertIn("другого запуска", caught.exception.message)
            await store.drop(mine)
            with self.assertRaises(FatalError) as caught:
                await ctx.photo(ref)
            self.assertIn("удалён", caught.exception.message)

        run(scenario())

    def test_send_photo_uploads_a_screenshot(self) -> None:
        block, bot, ctx = SendPhoto(), FakeBot(), FakeContext()
        ref = f"shot:{uuid4()}:1"
        settings = block.parse_settings(
            {"credential_id": str(uuid4()), "chat_id": "1", "photo": ref}
        )
        run(block.call(bot, settings, ctx))  # type: ignore[arg-type]
        self.assertEqual(bot.sent, [b"jpeg"])
        self.assertEqual(ctx.photos, [ref])
        settings = block.parse_settings(
            {"credential_id": str(uuid4()), "chat_id": "1", "photo": "AgACfile"}
        )
        run(block.call(bot, settings, ctx))  # type: ignore[arg-type]
        self.assertEqual(bot.sent[-1], "AgACfile")

    def test_ai_needs_no_bot_for_a_screenshot(self) -> None:
        block = AskAi()
        self.assertIsNone(block.schema_requirement({"photo_file_id": "{{ n2.screenshot }}"}))
        self.assertEqual(
            block.schema_requirement({"photo_file_id": "{{ n1.photo.file_id }}"})[1],  # type: ignore[index]
            PHOTO_NEEDS_BOT,
        )


class ProxyTest(unittest.TestCase):
    """The proxy refuses the internal network and passes allowed hosts."""

    async def site(self) -> tuple[asyncio.Server, int, list[bytes]]:
        heads: list[bytes] = []

        async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
            heads.append(await reader.readuntil(b"\r\n\r\n"))
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\n\r\nok")
            await writer.drain()
            writer.close()

        server = await asyncio.start_server(handle, "127.0.0.1", 0)
        return server, server.sockets[0].getsockname()[1], heads

    async def ask(self, proxy_port: int, request: bytes) -> bytes:
        reader, writer = await asyncio.open_connection("127.0.0.1", proxy_port)
        writer.write(request)
        await writer.drain()
        answer = await asyncio.wait_for(reader.read(), 10)
        writer.close()
        return answer

    def test_internal_addresses_are_refused(self) -> None:
        async def scenario() -> None:
            proxy = EgressProxy(0, frozenset())
            await proxy.start()
            assert proxy._server is not None
            port = proxy._server.sockets[0].getsockname()[1]
            try:
                for request in (
                    b"CONNECT 127.0.0.1:443 HTTP/1.1\r\nHost: 127.0.0.1:443\r\n\r\n",
                    b"GET http://10.0.0.5:8080/ HTTP/1.1\r\nHost: 10.0.0.5\r\n\r\n",
                    b"GET http://[::1]:5003/ HTTP/1.1\r\nHost: x\r\n\r\n",
                    b"CONNECT example.com:22 HTTP/1.1\r\n\r\n",
                ):
                    with self.subTest(request=request[:30]):
                        answer = await self.ask(port, request)
                        self.assertTrue(answer.startswith(b"HTTP/1.1 403"), answer)
                        self.assertIn(b"X-AutoFlow-Proxy: denied", answer)
                self.assertEqual(proxy.denial("127.0.0.1"), BLOCKED)
                self.assertIn("Порт 22", proxy.denial("example.com") or "")
            finally:
                await proxy.stop()

        run(scenario())

    def test_allowed_host_gets_one_request_per_connection(self) -> None:
        async def scenario() -> None:
            server, site_port, heads = await self.site()
            proxy = EgressProxy(0, frozenset({"127.0.0.1"}))
            await proxy.start()
            assert proxy._server is not None
            port = proxy._server.sockets[0].getsockname()[1]
            try:
                answer = await self.ask(
                    port,
                    f"GET http://127.0.0.1:{site_port}/a?b=1 HTTP/1.1\r\nHost: 127.0.0.1\r\n"
                    "Proxy-Connection: keep-alive\r\nConnection: keep-alive\r\n\r\n".encode(),
                )
                self.assertTrue(answer.endswith(b"ok"), answer)
                head = heads[0].decode()
                self.assertTrue(head.startswith("GET /a?b=1 HTTP/1.1"), head)
                self.assertIn("Connection: close", head)
                self.assertNotIn("keep-alive", head.lower())
            finally:
                await proxy.stop()
                server.close()

        run(scenario())


if __name__ == "__main__":
    unittest.main()
