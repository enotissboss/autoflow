"""Интеграции: безопасный HTTP, «HTTP-запрос», почта, Bitrix24/Notion/amoCRM/Метрика, личные сообщения.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import asyncio
import json
import socket
import sys
import types
import unittest
import uuid
from email.message import EmailMessage
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

try:  # without .env the real settings do not load; these tests do not need them
    import allautimize.core.settings  # noqa: F401
except Exception:
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

import httpx  # noqa: E402

from allautimize.application.blocks.amocrm.blocks import AmoCreateLead  # noqa: E402
from allautimize.application.blocks.base import (  # noqa: E402
    FatalError,
    HttpReply,
    TriggerEvent,
    TriggerKind,
)
from allautimize.application.blocks.bitrix24.blocks import BitrixFindContact  # noqa: E402
from allautimize.application.blocks.email.blocks import EmailReceived, addresses  # noqa: E402
from allautimize.application.blocks.http.request import ERROR_PORT, HttpRequest  # noqa: E402
from allautimize.application.blocks.metrika.blocks import MetrikaConversion  # noqa: E402
from allautimize.application.blocks.notion.api import notion_id, to_property  # noqa: E402
from allautimize.application.blocks.telegram.base import author_of, target_chat  # noqa: E402
from allautimize.application.clients.mail import html_to_text, letter_payload  # noqa: E402
from allautimize.application.clients.safe_http import SafeHttp, public_addresses  # noqa: E402
from allautimize.application.executor.context import BoundTelegramAccount  # noqa: E402
from allautimize.application.services.credential_types import TelegramUserData  # noqa: E402

_PUBLIC = "93.184.216.34"


def _resolver(ip: str) -> Any:
    async def getaddrinfo(host: str, port: int, **_: Any) -> list[Any]:
        family = socket.AF_INET6 if ":" in ip else socket.AF_INET
        return [(family, socket.SOCK_STREAM, 6, "", (ip, port))]

    return getaddrinfo


class _Http:
    """HttpClient of a run that answers from a list and remembers the requests."""

    def __init__(self, *replies: HttpReply) -> None:
        self.replies = list(replies)
        self.sent: list[dict[str, Any]] = []

    async def request(self, method: str, url: str, **kwargs: Any) -> HttpReply:
        self.sent.append({"method": method, "url": url, **kwargs})
        return self.replies.pop(0)


def _json(status: int, body: Any) -> HttpReply:
    return HttpReply(status=status, content=json.dumps(body).encode())


class SafeHttpTest(unittest.IsolatedAsyncioTestCase):
    async def _refused(self, url: str, ip: str = _PUBLIC) -> str:
        http = SafeHttp(httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200))))
        with patch.object(asyncio.get_running_loop(), "getaddrinfo", _resolver(ip)):
            with self.assertRaises(FatalError) as caught:
                await http.request("GET", url)
        return caught.exception.message

    async def test_internal_addresses_are_refused(self) -> None:
        for url in (
            "http://localhost/",
            "http://127.0.0.1:8080/",
            "http://10.0.0.5/",
            "http://169.254.169.254/latest/meta-data/",
            "http://[::1]/",
            "http://postgres.internal/",
        ):
            self.assertIn("внутренней сети", await self._refused(url), url)

    async def test_a_name_of_a_private_address_is_refused(self) -> None:
        self.assertIn("внутренней сети", await self._refused("https://evil.example/", "192.168.1.10"))

    async def test_scheme_and_port(self) -> None:
        self.assertIn("http", await self._refused("ftp://example.com/"))
        self.assertIn("Порт 22", await self._refused("http://example.com:22/"))

    async def test_pinned_ip_host_header_and_redirect_without_secret(self) -> None:
        seen: list[httpx.Request] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(request)
            if len(seen) == 1:
                return httpx.Response(302, headers={"Location": "https://other.example/next"})
            return httpx.Response(200, json={"ok": True})

        http = SafeHttp(httpx.AsyncClient(transport=httpx.MockTransport(handler)))
        with patch.object(asyncio.get_running_loop(), "getaddrinfo", _resolver(_PUBLIC)):
            reply = await http.request(
                "GET", "https://api.example/x", headers={"Authorization": "Bearer s3cret"}
            )
        self.assertEqual(reply.json(), {"ok": True})
        self.assertEqual(seen[0].url.host, _PUBLIC)
        self.assertEqual(seen[0].headers["host"], "api.example")
        self.assertEqual(seen[0].extensions.get("sni_hostname"), "api.example")
        self.assertNotIn("authorization", seen[1].headers)

    async def test_key_goes_only_to_its_domain(self) -> None:
        http = SafeHttp(httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200))))
        with patch.object(asyncio.get_running_loop(), "getaddrinfo", _resolver(_PUBLIC)):
            with self.assertRaises(FatalError):
                await http.request("GET", "https://evil.example/", allowed_host="api.example.com")
            ok = await http.request("GET", "https://v2.api.example.com/", allowed_host="api.example.com")
        self.assertEqual(ok.status, 200)

    async def test_big_answer_is_cut(self) -> None:
        body = b"x" * (3 * 1024 * 1024)
        http = SafeHttp(httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(200, content=body))))
        with patch.object(asyncio.get_running_loop(), "getaddrinfo", _resolver(_PUBLIC)):
            reply = await http.request("GET", "https://example.com/")
        self.assertTrue(reply.truncated)
        self.assertEqual(len(reply.content), 2 * 1024 * 1024)

    async def test_public_addresses_of_a_literal(self) -> None:
        self.assertEqual(await public_addresses("8.8.8.8", 443), ["8.8.8.8"])


class HttpRequestTest(unittest.IsolatedAsyncioTestCase):
    def _ctx(self, http: _Http, key: dict[str, Any] | None = None) -> Any:
        ctx = MagicMock()
        ctx.http = AsyncMock(return_value=http)
        ctx.credential = AsyncMock(return_value=key)
        return ctx

    async def test_json_fields_keep_types_and_key_goes_to_its_domain(self) -> None:
        http = _Http(_json(200, {"order": {"id": 7}}))
        key = {"auth": "header", "name": "X-Token", "secret": "s", "allowed_domain": "api.shop.ru"}
        block = HttpRequest()
        settings = block.parse_settings(
            {
                "method": "POST",
                "url": "https://api.shop.ru/orders",
                "credential_id": str(uuid.uuid4()),
                "body_type": "json_fields",
                "fields": [{"name": "qty", "value": 3}, {"name": "name", "value": 'Торт "Наполеон"'}],
            }
        )
        result = await block.run(settings, self._ctx(http, key))
        sent = http.sent[0]
        self.assertEqual(json.loads(sent["content"]), {"qty": 3, "name": 'Торт "Наполеон"'})
        self.assertEqual(sent["headers"]["X-Token"], "s")
        self.assertEqual(sent["allowed_host"], "api.shop.ru")
        self.assertEqual(result.output.body["order"]["id"], 7)

    async def test_error_port_or_fail(self) -> None:
        block = HttpRequest()
        port = block.parse_settings({"url": "https://a.ru/", "on_error": "port"})
        result = await block.run(port, self._ctx(_Http(_json(404, {"error": "no"}))))
        self.assertEqual((result.port, result.output.status), (ERROR_PORT, 404))
        fail = block.parse_settings({"url": "https://a.ru/"})
        with self.assertRaises(FatalError):
            await block.run(fail, self._ctx(_Http(_json(400, {}))))


class EmailTest(unittest.TestCase):
    def test_letter_and_trigger_filters(self) -> None:
        message = EmailMessage()
        message["From"] = "Анна <anna@shop.ru>"
        message["To"] = "sales@me.ru"
        message["Subject"] = "Заявка №5"
        message["Message-ID"] = "<abc@shop.ru>"
        message.set_content("Текст")
        message.add_alternative("<p>Привет,<br>нужен <b>торт</b></p>", subtype="html")
        payload = letter_payload(message.as_bytes(), "INBOX")
        self.assertEqual(payload["from"], {"address": "anna@shop.ru", "name": "Анна"})
        self.assertEqual(payload["text"], "Текст")
        block = EmailReceived()
        event = TriggerEvent(TriggerKind.EMAIL, payload)
        fits = block.parse_settings({"credential_id": str(uuid.uuid4()), "subject_contains": "заявка"})
        other = block.parse_settings({"credential_id": str(uuid.uuid4()), "from_contains": "@bank.ru"})
        self.assertEqual(block.matches(fits, event).message_id, "<abc@shop.ru>")
        self.assertIsNone(block.matches(other, event))

    def test_html_and_addresses(self) -> None:
        self.assertEqual(html_to_text("<style>x</style><p>Да</p><p>Нет</p>"), "Да\n\nНет")
        self.assertEqual(addresses("a@b.ru; c@d.ru", "Кому"), ["a@b.ru", "c@d.ru"])
        with self.assertRaises(FatalError):
            addresses("не адрес", "Кому")


class ServicesTest(unittest.IsolatedAsyncioTestCase):
    def _ctx(self, http: _Http, data: dict[str, Any]) -> Any:
        ctx = MagicMock()
        ctx.http = AsyncMock(return_value=http)
        ctx.credential = AsyncMock(return_value=data)
        return ctx

    async def test_bitrix_find_contact(self) -> None:
        hook = {"webhook_url": "https://p.bitrix24.ru/rest/1/abc/"}
        http = _Http(_json(200, {"result": {"CONTACT": [42]}}), _json(200, {"result": {"NAME": "Анна"}}))
        block = BitrixFindContact()
        settings = block.parse_settings({"credential_id": str(uuid.uuid4()), "value": "+7999"})
        result = await block.run(settings, self._ctx(http, hook))
        self.assertEqual((result.port, result.output.contact_id, result.output.name), ("found", 42, "Анна"))
        self.assertEqual(http.sent[0]["url"], "https://p.bitrix24.ru/rest/1/abc/crm.duplicate.findbycomm.json")
        self.assertEqual(http.sent[0]["allowed_host"], "p.bitrix24.ru")

    async def test_bitrix_rights_error_is_russian(self) -> None:
        hook = {"webhook_url": "https://p.bitrix24.ru/rest/1/abc/"}
        http = _Http(_json(401, {"error": "insufficient_scope", "error_description": "x"}))
        block = BitrixFindContact()
        settings = block.parse_settings({"credential_id": str(uuid.uuid4()), "value": "+7999"})
        with self.assertRaises(FatalError) as caught:
            await block.run(settings, self._ctx(http, hook))
        self.assertIn("нет нужных прав", caught.exception.message)

    async def test_amo_lead_with_contact(self) -> None:
        data = {"account": "https://shop.amocrm.ru", "token": "t" * 120}
        http = _Http(_json(200, [{"id": 11, "contact_id": 22}]))
        block = AmoCreateLead()
        settings = block.parse_settings(
            {"credential_id": str(uuid.uuid4()), "name": "Заявка", "price": "1 500", "phone": "+7999"}
        )
        result = await block.run(settings, self._ctx(http, data))
        lead = json.loads(http.sent[0]["content"])[0]
        self.assertEqual(lead["price"], 1500)
        self.assertEqual(lead["_embedded"]["contacts"][0]["custom_fields_values"][0]["field_code"], "PHONE")
        self.assertEqual(result.output.url, "https://shop.amocrm.ru/leads/detail/11")

    async def test_metrika_csv(self) -> None:
        http = _Http(_json(200, {"uploading": {"id": 5, "status": "UPLOADED"}}))
        block = MetrikaConversion()
        settings = block.parse_settings(
            {"credential_id": str(uuid.uuid4()), "client_id": "123", "target": "lead", "when": "1700000000"}
        )
        result = await block.run(settings, self._ctx(http, {"token": "t", "counter_id": 9}))
        self.assertIn(b"ClientId,Target,DateTime\n123,lead,1700000000\n", http.sent[0]["content"])
        self.assertEqual(result.output.upload_id, 5)

    def test_notion_values(self) -> None:
        self.assertEqual(notion_id("https://www.notion.so/ws/Db-0123456789abcdef0123456789abcdef?v=1", "База"),
                         "0123456789abcdef0123456789abcdef")
        self.assertEqual(to_property("Цена", {"type": "number"}, "1,5"), {"number": 1.5})
        self.assertEqual(to_property("Теги", {"type": "multi_select"}, "a, b")["multi_select"][1], {"name": "b"})
        with self.assertRaises(FatalError):
            to_property("Люди", {"type": "people"}, "x")


class PrivateMessagesTest(unittest.IsolatedAsyncioTestCase):
    async def test_target_chat(self) -> None:
        client = MagicMock(user_chat=AsyncMock(return_value=555))
        ctx = MagicMock(trigger_payload={"message": {"from": {"id": 77}, "chat": {"id": -100}}})
        self.assertEqual(await target_chat(client, "chat", "-100", "", ctx), -100)
        self.assertEqual(await target_chat(client, "author", "", "", ctx), 77)
        self.assertEqual(await target_chat(client, "person", "", "123", ctx), 123)
        self.assertEqual(await target_chat(client, "person", "", "@ivan_p", ctx), 555)
        with self.assertRaises(FatalError):
            author_of({"time": "09:00"})

    async def test_account_new_dialogs_limit(self) -> None:
        data = TelegramUserData(api_id=1, api_hash="0" * 32, session="s", user_id=9)
        limiter = MagicMock(
            known=AsyncMock(return_value=False),
            add_up_to=AsyncMock(return_value=False),
            wait_for_slot=AsyncMock(return_value=True),
        )
        account = BoundTelegramAccount(MagicMock(), MagicMock(), data, limiter)
        with self.assertRaises(FatalError) as caught:
            await account.send_message(123, "Привет")
        self.assertIn("Лимит новых личных диалогов", caught.exception.message)
        # A group is not a private dialog: no limit of new dialogs.
        limiter.add_up_to.reset_mock()
        account._client = MagicMock(send_message=AsyncMock(return_value=1))
        account._accounts = MagicMock(get=AsyncMock(return_value=object()))
        self.assertEqual(await account.send_message(-100123, "Привет"), 1)
        limiter.add_up_to.assert_not_called()


if __name__ == "__main__":
    unittest.main()
