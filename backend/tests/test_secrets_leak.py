"""Secrets of credentials do not get into outputs of blocks and templates (ТЗ «многопользовательский режим»).

In a group an editor builds schemas on the owner's credentials: the values must stay with the
owner. Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import sys
import types
import unittest
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

try:  # without .env the real settings do not load
    import allautimize.core.settings  # noqa: F401
except Exception:  # pragma: no cover - depends on the environment
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.blocks.base import FatalError  # noqa: E402
from allautimize.application.blocks.registry import default_registry  # noqa: E402
from allautimize.application.blocks.templates import render  # noqa: E402
from allautimize.application.executor.context import RunContext  # noqa: E402
from allautimize.application.models.api.credentials import Credential  # noqa: E402

TOKEN = "123456:SECRET-TOKEN-VALUE-abcdefghijklmnopqrstu"
_SECRET_PARTS = ("token", "secret", "api_key", "private_key", "password", "data_encrypted")


#: frozenset[str]: Not secrets though they look so: the number of AI tokens of an answer.
_NOT_SECRETS = frozenset({"tokens"})


def _secret_like(name: str) -> bool:
    lowered = name.lower()
    return lowered not in _NOT_SECRETS and any(part in lowered for part in _SECRET_PARTS)


class SecretsDoNotLeakTest(unittest.IsolatedAsyncioTestCase):
    def test_no_block_outputs_a_secret_field(self) -> None:
        for block in default_registry().all():
            names = block.Output.model_json_schema().get("properties", {})
            leaked = [n for n in names if _secret_like(n)]
            self.assertEqual(leaked, [], f"{block.type} outputs {leaked}")

    def test_templates_reach_only_outputs_of_nodes(self) -> None:
        outputs = {"n1": {"text": "привет"}}
        self.assertEqual(render("{{ n1.text }}", outputs), "привет")
        for ref in ("{{ credentials.token }}", "{{ secrets }}", "{{ owner.token }}"):
            with self.assertRaises(FatalError):
                render(ref, outputs)

    def test_credential_in_api_has_no_secret(self) -> None:
        self.assertEqual([n for n in Credential.model_fields if _secret_like(n)], [])

    async def test_run_context_does_not_keep_the_token(self) -> None:
        execution = MagicMock(
            id=uuid4(), automation_id=uuid4(), is_test=True, trigger_payload={}, started_at=datetime.now(UTC)
        )
        secrets = MagicMock(telegram=AsyncMock(return_value=TOKEN))
        bots = MagicMock()
        bots.get.return_value = MagicMock(id=1)
        ctx = RunContext(
            execution,
            uuid4(),
            secrets,
            bots,
            MagicMock(),
            MagicMock(),
            MagicMock(),
            MagicMock(),
            MagicMock(),
            MagicMock(),
            [],
        )
        await ctx.telegram(uuid4())
        self.assertNotIn(TOKEN, repr(vars(ctx)))
        self.assertNotIn(TOKEN, repr(ctx.trigger_payload))


if __name__ == "__main__":
    unittest.main()
