"""Steps of «Действия на сайте» in a real Chromium behind the checking proxy.

Needs the ``browser`` group and Chromium (``uv run playwright install chromium``), otherwise
skipped; in the image of the ``browser`` process everything is there::

    docker compose run --rm --no-deps -v ./backend/tests:/app/tests browser \
        python -m unittest tests.test_browser_runner

The site is local (``127.0.0.1``, allowed for the proxy like the stand's mock); ``localhost``
is not allowed and stands for the internal network.
"""

import asyncio
import base64
import socket
import unittest
from typing import Any
from uuid import uuid4

try:
    from playwright.async_api import async_playwright
except ImportError:  # pragma: no cover - the browser group is not installed
    async_playwright = None  # type: ignore[assignment]

from allautimize.application.models.app.browser import BrowserStep  # noqa: E402
from allautimize.application.models.messages.browser import BrowserTask  # noqa: E402
from allautimize.core.settings import settings  # noqa: E402

PAGE = """<!doctype html><html><head><title>Стенд</title></head><body>
<h1>Мок-сайт</h1>
<button onclick="setTimeout(() => document.getElementById('s').textContent = 'Секрет 42', 1000)">
Показать</button>
<p id="s"></p>
<label>Имя <input id="name"></label>
<input placeholder="Город" id="city">
<button onclick="document.getElementById('r').textContent =
  'Привет, ' + document.getElementById('name').value + ' из ' + document.getElementById('city').value">
Отправить</button>
<p id="r"></p>
<a href="/tab" target="_blank">Новая вкладка</a>
<img src="http://localhost:1/inner.png">
</body></html>"""
TAB = "<!doctype html><html><head><title>Вкладка</title></head><body>Вторая вкладка</body></html>"


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _chromium_ready() -> bool:
    if async_playwright is None:
        return False

    async def check() -> bool:
        async with async_playwright() as playwright:
            try:
                browser = await playwright.chromium.launch()
            except Exception:
                return False
            await browser.close()
            return True

    return asyncio.run(check())


async def _site() -> tuple[asyncio.Server, int]:
    async def handle(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        head = (await reader.readuntil(b"\r\n\r\n")).decode()
        body = (TAB if head.startswith("GET /tab") else PAGE).encode()
        writer.write(
            b"HTTP/1.1 200 OK\r\nContent-Type: text/html; charset=utf-8\r\n"
            + f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n".encode()
            + body
        )
        await writer.drain()
        writer.close()

    server = await asyncio.start_server(handle, "127.0.0.1", 0)
    return server, int(server.sockets[0].getsockname()[1])


@unittest.skipUnless(_chromium_ready(), "нет Chromium: uv run playwright install chromium")
class RunnerTest(unittest.TestCase):
    def setUp(self) -> None:
        settings.BROWSER.STEP_TIMEOUT = 2
        settings.BROWSER.PAGE_TIMEOUT = 10

    def scenario(self, steps: list[dict[str, Any]], error_screenshot: bool = True) -> Any:
        from allautimize.application.browser.pool import BrowserPool
        from allautimize.application.browser.proxy import EgressProxy
        from allautimize.application.browser.runner import ScenarioRunner

        async def go() -> Any:
            server, port = await _site()
            proxy = EgressProxy(_free_port(), frozenset({"127.0.0.1"}))
            pool = BrowserPool(proxy)
            await proxy.start()
            await pool.start()
            try:
                task = BrowserTask(
                    execution_id=uuid4(),
                    node_id="n2",
                    steps=[
                        BrowserStep.model_validate(
                            {**s, "url": s.get("url", "").replace("PORT", str(port))}
                        )
                        for s in steps
                    ],
                    error_screenshot=error_screenshot,
                )
                return await ScenarioRunner(pool, proxy).run(task)
            finally:
                await pool.stop()
                await proxy.stop()
                server.close()

        return asyncio.run(go())

    def test_press_type_wait_and_screenshot(self) -> None:
        reply = self.scenario(
            [
                {"kind": "open", "url": "http://127.0.0.1:PORT/"},
                {"kind": "click", "text": "показать"},
                {"kind": "wait", "seconds": 2},
                {"kind": "type", "field": "Имя", "value": "Аня"},
                {"kind": "type", "field": "Город", "value": "Казани", "enter": True},
                {"kind": "click", "text": "Отправить", "exact": True},
                {"kind": "screenshot", "full_page": True},
            ]
        )
        self.assertTrue(reply.ok, reply.error)
        self.assertEqual(reply.title, "Стенд")
        self.assertIn("Секрет 42", reply.text)
        self.assertIn("Привет, Аня из Казани", reply.text)
        self.assertEqual(len(reply.screenshots), 1)
        self.assertTrue(base64.b64decode(reply.screenshots[0]).startswith(b"\xff\xd8"))  # JPEG
        self.assertEqual(reply.error_screenshot, "")

    def test_type_into_the_focused_field(self) -> None:
        reply = self.scenario(
            [
                {"kind": "open", "url": "http://127.0.0.1:PORT/"},
                {"kind": "click", "text": "Имя"},
                {"kind": "type", "value": "Борис"},
                {"kind": "click", "text": "Отправить"},
            ]
        )
        self.assertTrue(reply.ok, reply.error)
        self.assertIn("Привет, Борис", reply.text)

    def test_missing_caption_fails_its_step_with_a_screenshot(self) -> None:
        reply = self.scenario(
            [
                {"kind": "open", "url": "http://127.0.0.1:PORT/"},
                {"kind": "click", "text": "Войти"},
                {"kind": "screenshot"},
            ]
        )
        self.assertFalse(reply.ok)
        self.assertEqual(reply.failed_step, 2)
        self.assertEqual(reply.error, "Шаг 2: на странице нет надписи «Войти»")
        self.assertTrue(reply.error_screenshot)
        self.assertEqual(reply.screenshots, [])
        self.assertIn("Мок-сайт", reply.text)

    def test_internal_network_is_refused(self) -> None:
        reply = self.scenario([{"kind": "open", "url": "http://localhost:PORT/"}], False)
        self.assertFalse(reply.ok)
        self.assertEqual(reply.error, "Шаг 1: Адрес недоступен: внутренняя сеть")
        self.assertEqual(reply.error_screenshot, "")

    def test_only_web_addresses_are_opened(self) -> None:
        # Сценарий мимо блока (прямо из очереди): file:, data:… не идут через прокси — шаг падает.
        for url in ("file:///etc/hostname", "data:text/html,<b>x</b>", "chrome://version"):
            with self.subTest(url=url):
                reply = self.scenario([{"kind": "open", "url": url}], False)
                self.assertFalse(reply.ok)
                self.assertEqual(
                    reply.error, "Шаг 1: адрес должен начинаться с http:// или https://"
                )

    def test_new_tab_is_followed(self) -> None:
        reply = self.scenario(
            [
                {"kind": "open", "url": "http://127.0.0.1:PORT/"},
                {"kind": "click", "text": "Новая вкладка"},
            ]
        )
        self.assertTrue(reply.ok, reply.error)
        self.assertTrue(reply.url.endswith("/tab"), reply.url)
        self.assertIn("Вторая вкладка", reply.text)


if __name__ == "__main__":
    unittest.main()
