"""Полные данные сообщения Telegram (TZ-controls, этап 1): ответ, топик, пост канала, файл,
закрепление, альбом одним запуском, отправка и ожидание в топике.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import asyncio
import sys
import types
import unittest
import uuid
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

try:  # without .env the real settings do not load; these tests do not need them
    import allautimize.core.settings  # noqa: F401
except Exception:
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.blocks.base import FatalError, TriggerEvent, TriggerKind  # noqa: E402
from allautimize.application.blocks.registry import default_registry  # noqa: E402
from allautimize.application.blocks.telegram.message_received import (  # noqa: E402
    TelegramMessage,
)
from allautimize.application.blocks.telegram.send_message import thread_of  # noqa: E402
from allautimize.application.clients.bot import TelegramUpdate  # noqa: E402
from allautimize.application.clients.telegram_user import message_payload  # noqa: E402
from allautimize.application.executor.workers import telegram_listener  # noqa: E402
from allautimize.application.executor.workers.telegram_listener import (  # noqa: E402
    TelegramListener,
    album_key,
    join_album,
)

REGISTRY = default_registry()
TRIGGER = REGISTRY.get("telegram.message_received", 3)
CHAT = {"id": -1001234567890, "type": "supergroup", "title": "Обсуждение"}
AUTHOR = {"id": 42, "is_bot": False, "first_name": "Аня", "username": "anya"}


def _message(message_id: int = 10, **extra: Any) -> dict[str, Any]:
    return {"message_id": message_id, "date": 1_761_550_000, "chat": CHAT, "from": AUTHOR, **extra}


def _photo(file_id: str) -> list[dict[str, Any]]:
    return [
        {"file_id": f"{file_id}-s", "file_unique_id": "u", "width": 90, "height": 60},
        {"file_id": file_id, "file_unique_id": "u", "width": 1280, "height": 960},
    ]


def _settings(**values: Any) -> Any:
    return TRIGGER.parse_settings({"credential_id": str(uuid.uuid4()), **values})


def _match(payload: dict[str, Any], **settings: Any) -> Any:
    return TRIGGER.matches(_settings(**settings), TriggerEvent(TriggerKind.TELEGRAM_MESSAGE, payload))


class MessageFieldsTest(unittest.TestCase):
    """Поля Bot API в форме схемы."""

    def test_reply_thread_channel_post_document_pinned(self) -> None:
        message = TelegramMessage.model_validate(
            _message(
                text="+ 3NLdb",
                reply_to_message=_message(7, caption="Скрин отправки", photo=_photo("p1")),
                message_thread_id=5,
                is_automatic_forward=True,
                sender_chat={"id": -1009, "type": "channel", "title": "Сделки"},
                media_group_id="777",
                document={"file_id": "d1", "file_name": "скрин.png", "mime_type": "image/png"},
                pinned_message=_message(3, text="Кошелёк TXyz"),
            )
        )
        self.assertEqual(message.reply_to.message_id, 7)
        self.assertEqual(message.reply_to.text, "Скрин отправки")
        self.assertEqual(message.reply_to.from_.id, 42)
        self.assertEqual(message.thread_id, 5)
        self.assertTrue(message.is_channel_post)
        self.assertEqual(message.sender_chat.title, "Сделки")
        self.assertEqual(message.media_group_id, "777")
        self.assertTrue(message.document.is_image)
        self.assertEqual(message.document.file_name, "скрин.png")
        self.assertEqual(message.pinned.message_id, 3)
        self.assertEqual(message.pinned.text, "Кошелёк TXyz")

    def test_old_messages_keep_working(self) -> None:
        message = TelegramMessage.model_validate(_message(text="привет"))
        self.assertEqual(message.reply_to.message_id, 0)
        self.assertEqual(message.thread_id, 0)
        self.assertFalse(message.is_channel_post)
        self.assertEqual(message.document.file_id, "")
        self.assertEqual(message.pinned.message_id, 0)


class TriggerV3Test(unittest.TestCase):
    """Новые настройки триггера v3; по умолчанию — как раньше."""

    def test_defaults_as_before(self) -> None:
        settings = _settings()
        self.assertEqual((settings.events, settings.kind, settings.thread_id), ("all", "all", 0))
        self.assertEqual(settings.albums, "split")
        self.assertIsNotNone(_match(_message(text="x")))
        self.assertIsNotNone(_match(_message(pinned_message=_message(3))))  # pins too, as before

    def test_events(self) -> None:
        pin = _message(pinned_message=_message(3, text="TXyz"))
        self.assertIsNone(_match(pin, events="messages"))
        self.assertIsNone(_match(_message(text="x"), events="pinned"))
        out = _match(pin, events="pinned")
        self.assertEqual(out.message.pinned.text, "TXyz")

    def test_kind_and_thread(self) -> None:
        reply = _message(text="+", reply_to_message=_message(7), message_thread_id=5)
        post = _message(text="Сделка №5", is_automatic_forward=True, message_thread_id=None)
        self.assertIsNotNone(_match(reply, kind="replies"))
        self.assertIsNone(_match(_message(text="x"), kind="replies"))
        self.assertIsNotNone(_match(post, kind="channel_posts"))
        self.assertIsNone(_match(reply, kind="channel_posts"))
        self.assertIsNotNone(_match(reply, thread_id=5))
        self.assertIsNone(_match(reply, thread_id=6))

    def test_single_photo_fills_photos(self) -> None:
        out = _match(_message(photo=_photo("p1"), caption="Скрин"))
        self.assertEqual(out.photo.file_id, "p1")
        self.assertEqual([p.file_id for p in out.photos], ["p1"])
        self.assertEqual(out.message_ids, [10])
        self.assertEqual(out.text, "Скрин")


class AlbumTest(unittest.TestCase):
    """Альбом — одно сообщение со всеми фото."""

    def _parts(self) -> list[TelegramUpdate]:
        return [
            TelegramUpdate(
                update_id=100 + i,
                message=_message(
                    11 + i,
                    media_group_id="g1",
                    photo=_photo(f"p{i}"),
                    **({"caption": "Сбив за 27.10"} if i == 1 else {}),
                ),
            )
            for i in (2, 0, 1)  # out of order
        ]

    def test_join(self) -> None:
        parts = self._parts()
        self.assertEqual(album_key(parts[0]), f"{CHAT['id']}:g1")
        self.assertIsNone(album_key(TelegramUpdate(update_id=1, message=_message(text="x"))))
        album = join_album(parts)
        self.assertEqual(album.dedup, f"album{CHAT['id']}_g1")
        out = TRIGGER.matches(
            _settings(albums="join"), TriggerEvent(TriggerKind.TELEGRAM_MESSAGE, album.message)
        )
        self.assertEqual([p.file_id for p in out.photos], ["p0", "p1", "p2"])
        self.assertEqual(out.message_ids, [11, 12, 13])
        self.assertEqual(out.text, "Сбив за 27.10")
        self.assertEqual(out.photo.file_id, "p0")

    def test_listener_sends_the_album_once(self) -> None:
        async def go() -> tuple[list[Any], list[Any]]:
            joiner = MagicMock(owner_id="o", settings=SimpleNamespace(albums="join"))
            splitter = MagicMock(owner_id="o", settings=SimpleNamespace(albums="split"))
            manager = MagicMock()
            manager.telegram_subscribers.return_value = {"c": [joiner, splitter]}
            listener = TelegramListener.__new__(TelegramListener)
            listener._manager = manager  # type: ignore[attr-defined]
            listener._wait_owners = {}  # type: ignore[attr-defined]
            listener._albums = {}  # type: ignore[attr-defined]
            listener._album_tasks = {}  # type: ignore[attr-defined]
            request = MagicMock(get=AsyncMock(return_value=MagicMock()))
            container = MagicMock()
            container.return_value.__aenter__ = AsyncMock(return_value=request)
            container.return_value.__aexit__ = AsyncMock(return_value=False)
            listener._container = container  # type: ignore[attr-defined]
            calls: list[Any] = []

            async def handle(starter: Any, cred: Any, update: Any, subs: Any) -> None:
                calls.append((update, subs))

            listener._handle = handle  # type: ignore[method-assign]
            with patch.object(telegram_listener, "ALBUM_WAIT", 0.05):
                for part in self._parts():
                    listener._collect("c", part)  # type: ignore[arg-type]
                await asyncio.sleep(0.2)
            return calls, [joiner]

        calls, joiners = asyncio.run(go())
        self.assertEqual(len(calls), 1)  # one run for the album
        update, subs = calls[0]
        self.assertEqual(subs, joiners)  # only the triggers that join albums
        self.assertEqual(len(update.message["album_parts"]), 3)


class AccountPayloadTest(unittest.TestCase):
    """Аккаунт (Telethon) отдаёт те же поля."""

    def test_thread_album_document(self) -> None:
        message = SimpleNamespace(
            id=55,
            date=SimpleNamespace(timestamp=lambda: 1_761_550_000),
            message="подпись",
            photo=None,
            reply_to_msg_id=54,
            reply_to=SimpleNamespace(reply_to_top_id=50, forum_topic=True, reply_to_msg_id=54),
            grouped_id=999,
            fwd_from=None,
            document=SimpleNamespace(
                mime_type="image/jpeg",
                attributes=[SimpleNamespace(file_name="чек.jpg")],
            ),
        )
        chat = SimpleNamespace()  # not a User/Channel → a group
        with patch(
            "allautimize.application.clients.telegram_user.utils.get_peer_id", return_value=-100
        ):
            payload = message_payload(message, chat, None)
        self.assertEqual(payload["message_thread_id"], 50)
        self.assertEqual(payload["media_group_id"], "999")
        self.assertEqual(payload["document"]["file_name"], "чек.jpg")
        parsed = TelegramMessage.model_validate({**payload, "text": payload.get("text", "")})
        self.assertTrue(parsed.document.is_image)
        self.assertEqual(parsed.reply_to.message_id, 54)


class TopicTest(unittest.TestCase):
    """Отправка и ожидание в топике."""

    def test_thread_of(self) -> None:
        self.assertIsNone(thread_of(""))
        self.assertIsNone(thread_of("0"))
        self.assertEqual(thread_of(" 5 "), 5)
        with self.assertRaises(FatalError):
            thread_of("общий")

    def test_send_to_topic_and_without(self) -> None:
        block = REGISTRY.get("telegram.send_message", 1)
        bot = MagicMock(send_message=AsyncMock(return_value=1))
        ctx = MagicMock(telegram=AsyncMock(return_value=bot))
        base = {"credential_id": str(uuid.uuid4()), "chat_id": "-100", "text": "Привет"}
        asyncio.run(block.run(block.parse_settings({**base, "thread_id": "5"}), ctx))
        self.assertEqual(bot.send_message.await_args.kwargs, {"thread_id": 5})
        asyncio.run(block.run(block.parse_settings(base), ctx))
        self.assertEqual(bot.send_message.await_args.kwargs, {})  # as before

    def test_wait_in_topic(self) -> None:
        block = REGISTRY.get("telegram.wait_message", 1)
        settings = block.parse_settings(
            {"credential_id": str(uuid.uuid4()), "chat_id": str(CHAT["id"]), "thread_id": "5"}
        )
        inside = _message(text="готово", message_thread_id=5, reply_to_message=_message(4))
        outside = _message(text="готово", message_thread_id=6)
        event = TriggerEvent(TriggerKind.TELEGRAM_MESSAGE, inside)
        result = block.on_event(settings, event)
        self.assertEqual(result.output.thread_id, 5)
        self.assertEqual(result.output.reply_to_message_id, 4)
        self.assertIsNone(
            block.on_event(settings, TriggerEvent(TriggerKind.TELEGRAM_MESSAGE, outside))
        )


if __name__ == "__main__":
    unittest.main()
