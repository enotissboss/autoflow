"""Типы сообщений Telegram (TZ-aurora, этап 1): кружок, видео, гифка, голосовое, файл; ссылка на
сообщение; реакции аккаунта; «Что в сообщении» и «Ждать сообщение» с новыми типами.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import sys
import types
import unittest
import uuid
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

try:  # without .env the real settings do not load; these tests do not need them
    import allautimize.core.settings  # noqa: F401
except Exception:
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from telethon import types as tl  # noqa: E402

from allautimize.application.blocks.base import TriggerEvent, TriggerKind  # noqa: E402
from allautimize.application.blocks.conditions.message_content import (  # noqa: E402
    MessageContent,
)
from allautimize.application.blocks.registry import default_registry  # noqa: E402
from allautimize.application.blocks.telegram.message_received import (  # noqa: E402
    TelegramMessage,
    message_link,
)
from allautimize.application.clients.telegram_user import message_payload  # noqa: E402

REGISTRY = default_registry()
TRIGGER = REGISTRY.get("telegram.message_received", 3)
CHAT = {"id": -1001234567890, "type": "supergroup", "title": "Смена"}
AUTHOR = {"id": 42, "is_bot": False, "first_name": "Аня", "username": "anya"}


def _message(message_id: int = 10, **extra: Any) -> dict[str, Any]:
    return {"message_id": message_id, "date": 1_761_550_000, "chat": CHAT, "from": AUTHOR, **extra}


def _event(payload: dict[str, Any]) -> TriggerEvent:
    return TriggerEvent(TriggerKind.TELEGRAM_MESSAGE, payload)


def _account(document: Any, reactions: Any = None, message: str = "") -> dict[str, Any]:
    """Payload of a Telethon message of a supergroup with a document."""
    tl_message = SimpleNamespace(
        id=55,
        date=SimpleNamespace(timestamp=lambda: 1_761_550_000),
        message=message,
        photo=None,
        reply_to_msg_id=None,
        reply_to=None,
        grouped_id=None,
        fwd_from=None,
        document=document,
        reactions=reactions,
    )
    chat = tl.Channel(
        id=1234567890,
        title="Смена",
        photo=tl.ChatPhotoEmpty(),
        date=None,
        megagroup=True,
    )
    return message_payload(tl_message, chat, None)


def _document(*attributes: Any, mime: str = "video/mp4") -> Any:
    return SimpleNamespace(mime_type=mime, attributes=list(attributes))


class BotMessageTest(unittest.TestCase):
    """Сообщение Bot API: тип, файл и ссылка."""

    def test_video_note(self) -> None:
        message = TelegramMessage.model_validate(
            _message(video_note={"file_id": "vn1", "file_unique_id": "u", "duration": 12, "length": 240})
        )
        self.assertEqual(message.content, "video_note")
        self.assertEqual(message.media.file_id, "vn1")
        self.assertEqual(message.media.duration, 12)
        self.assertEqual(message.link, "https://t.me/c/1234567890/10")

    def test_animation_wins_over_document(self) -> None:
        gif = {"file_id": "a1", "duration": 3, "mime_type": "video/mp4"}
        message = TelegramMessage.model_validate(_message(animation=gif, document=gif))
        self.assertEqual(message.content, "animation")
        self.assertEqual(message.media.mime_type, "video/mp4")

    def test_kinds(self) -> None:
        cases = {
            "text": _message(text="привет"),
            "photo": _message(caption="чек", photo=[{"file_id": "p", "width": 1, "height": 1}]),
            "video": _message(video={"file_id": "v", "duration": 5}),
            "voice": _message(voice={"file_id": "g", "duration": 2}),
            "document": _message(document={"file_id": "d", "mime_type": "application/pdf"}),
            "": _message(sticker={"file_id": "s"}),
        }
        for kind, raw in cases.items():
            with self.subTest(kind=kind):
                self.assertEqual(TelegramMessage.model_validate(raw).content, kind)

    def test_saved_output_keeps_its_fields(self) -> None:
        first = TelegramMessage.model_validate(_message(video={"file_id": "v", "duration": 5}))
        again = TelegramMessage.model_validate(first.model_dump(mode="json", by_alias=True))
        self.assertEqual(again.content, "video")
        self.assertEqual(again.media.file_id, "v")
        self.assertEqual(again.link, first.link)

    def test_links(self) -> None:
        self.assertEqual(
            message_link({"id": -1001, "type": "channel", "username": "news"}, 5),
            "https://t.me/news/5",
        )
        self.assertEqual(message_link({"id": -1001234, "type": "supergroup"}, 5), "https://t.me/c/1234/5")
        self.assertEqual(message_link({"id": 42, "type": "private", "username": "anya"}, 5), "")
        self.assertEqual(message_link({"id": -555, "type": "group"}, 5), "")

    def test_trigger_output(self) -> None:
        output = TRIGGER.matches(
            TRIGGER.parse_settings({"credential_id": str(uuid.uuid4())}),
            _event(_message(video_note={"file_id": "vn1", "duration": 7})),
        )
        self.assertEqual(output.message.content, "video_note")
        self.assertFalse(output.has_photo)


class AccountMessageTest(unittest.TestCase):
    """Аккаунт (Telethon) отдаёт те же поля."""

    def test_round_video(self) -> None:
        payload = _account(_document(tl.DocumentAttributeVideo(duration=14.6, w=384, h=384, round_message=True)))
        message = TelegramMessage.model_validate({**payload, "text": ""})
        self.assertEqual(message.content, "video_note")
        self.assertEqual(message.media.duration, 14)
        self.assertEqual(message.media.file_id, payload["document"]["file_id"])  # as before
        self.assertEqual(message.link, "https://t.me/c/1234567890/55")

    def test_video_gif_voice_file(self) -> None:
        cases = {
            "video": _document(tl.DocumentAttributeVideo(duration=30, w=1280, h=720)),
            "animation": _document(
                tl.DocumentAttributeVideo(duration=2, w=320, h=240), tl.DocumentAttributeAnimated()
            ),
            "voice": _document(tl.DocumentAttributeAudio(duration=9, voice=True), mime="audio/ogg"),
            "document": _document(tl.DocumentAttributeFilename(file_name="ПП.pdf"), mime="application/pdf"),
        }
        for kind, document in cases.items():
            with self.subTest(kind=kind):
                message = TelegramMessage.model_validate({**_account(document), "text": ""})
                self.assertEqual(message.content, kind)

    def test_reactions(self) -> None:
        reactions = SimpleNamespace(
            results=[
                tl.ReactionCount(reaction=tl.ReactionEmoji(emoticon="👍"), count=2, chosen_order=0),
                tl.ReactionCount(reaction=tl.ReactionEmoji(emoticon="🔥"), count=1),
                tl.ReactionCount(reaction=tl.ReactionCustomEmoji(document_id=1), count=4),
            ]
        )
        payload = _account(None, reactions=reactions, message="Ордер 12")
        message = TelegramMessage.model_validate(payload)
        self.assertEqual(message.content, "text")
        self.assertEqual([(r.emoji, r.count, r.mine) for r in message.reactions], [("👍", 2, True), ("🔥", 1, False)])


class ConditionTest(unittest.TestCase):
    """«Что в сообщении»: новые типы по «Что пришло», старые — как раньше."""

    def _port(self, **settings: Any) -> str:
        block = MessageContent()
        return block.decide(block.parse_settings(settings)).port

    def test_new_kinds(self) -> None:
        self.assertEqual(self._port(expected="video_note", content="video_note"), "true")
        self.assertEqual(self._port(expected="video_note", content="video"), "false")
        self.assertEqual(self._port(expected="document", content=""), "false")

    def test_old_kinds_ignore_content(self) -> None:
        self.assertEqual(self._port(expected="photo", photo="AgAC", content="video_note"), "true")
        self.assertEqual(self._port(expected="text", text="hi"), "true")


class WaitMessageTest(unittest.TestCase):
    """«Ждать сообщение: только кружок»."""

    def test_only_video_note(self) -> None:
        block = REGISTRY.get("telegram.wait_message", 1)
        settings = block.parse_settings(
            {"credential_id": str(uuid.uuid4()), "chat_id": str(CHAT["id"]), "content": "video_note"}
        )
        self.assertIsNone(block.on_event(settings, _event(_message(text="скоро будет"))))
        result = block.on_event(settings, _event(_message(video_note={"file_id": "vn", "duration": 9})))
        self.assertEqual(result.output.content, "video_note")
        self.assertEqual(result.output.media.file_id, "vn")
        self.assertEqual(result.output.link, "https://t.me/c/1234567890/10")


if __name__ == "__main__":
    unittest.main()
