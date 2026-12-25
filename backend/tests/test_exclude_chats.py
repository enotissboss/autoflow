"""Chat blacklist of ``telegram.message_received`` v2: ``exclude_chat_ids`` (optional, version stays 2).

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import unittest
from typing import Any

from allautimize.application.blocks.base import TriggerEvent, TriggerKind
from allautimize.application.blocks.telegram.message_received import (
    MessageReceivedV2,
    MessageReceivedV2Settings,
)

_CRED = "00000000-0000-4000-8000-000000000001"


def _event(chat_id: int) -> TriggerEvent:
    return TriggerEvent(
        kind=TriggerKind.TELEGRAM_MESSAGE,
        payload={"message_id": 1, "date": 1700000000, "chat": {"id": chat_id, "type": "group"}, "text": "hi"},
    )


def _settings(**extra: Any) -> MessageReceivedV2Settings:
    return MessageReceivedV2Settings.model_validate({"credential_id": _CRED, **extra})


class ExcludeChatsTest(unittest.TestCase):
    def test_old_settings_without_field_hear_all(self) -> None:
        settings = _settings()
        self.assertEqual(settings.exclude_chat_ids, [])
        self.assertIsNotNone(MessageReceivedV2().matches(settings, _event(-100)))

    def test_excluded_chat_is_skipped(self) -> None:
        settings = _settings(exclude_chat_ids=[-100, 5])
        self.assertIsNone(MessageReceivedV2().matches(settings, _event(-100)))
        self.assertIsNotNone(MessageReceivedV2().matches(settings, _event(7)))

    def test_exclude_wins_over_include(self) -> None:
        settings = _settings(chat_ids=[-100, 7], exclude_chat_ids=[-100])
        self.assertIsNone(MessageReceivedV2().matches(settings, _event(-100)))
        self.assertIsNotNone(MessageReceivedV2().matches(settings, _event(7)))


if __name__ == "__main__":
    unittest.main()
