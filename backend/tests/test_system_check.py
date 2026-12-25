"""System check of the administrator (contract v0.14): ``SystemCheckService.run``.

Standard ``unittest``. Run from ``backend``: ``uv run python -m unittest discover -s tests``.
"""

import sys
import types
import unittest
from unittest.mock import AsyncMock, MagicMock

try:  # without .env the real settings do not load; the service does not need them here
    import allautimize.core.settings  # noqa: F401
except Exception:  # pragma: no cover - depends on the environment
    fake = types.ModuleType("allautimize.core.settings")
    fake.settings = MagicMock()  # type: ignore[attr-defined]
    sys.modules["allautimize.core.settings"] = fake

from allautimize.application.services.system_check import SystemCheckService  # noqa: E402


def _service(
    postgres: bool = True,
    consumers: int | None = 1,
    counts: tuple[int, int] = (0, 0),
    broken: list[tuple[str, str]] | None = None,
) -> tuple[SystemCheckService, MagicMock]:
    health = MagicMock(
        check_postgres=AsyncMock(return_value=postgres),
        check_redis=AsyncMock(return_value=True),
        check_rabbitmq=AsyncMock(return_value=True),
        runs_consumers=AsyncMock(return_value=consumers),
    )
    executions = MagicMock(health_counts=AsyncMock(return_value=counts))
    automations = MagicMock(list_trigger_errors=AsyncMock(return_value=broken or []))
    return SystemCheckService(health, executions, automations), executions


class SystemCheckTest(unittest.IsolatedAsyncioTestCase):
    async def test_all_fine(self) -> None:
        service, _ = _service()
        items = await service.run()
        self.assertEqual(
            [i.key for i in items],
            ["postgres", "redis", "rabbitmq", "executor", "triggers", "stuck_runs", "failed_runs"],
        )
        self.assertTrue(all(i.ok for i in items))

    async def test_executor_down_and_broken_trigger(self) -> None:
        service, _ = _service(consumers=0, broken=[("Заявки", "токен отозван")], counts=(3, 2))
        items = {i.key: i for i in await service.run()}
        self.assertFalse(items["executor"].ok)
        self.assertFalse(items["triggers"].ok)
        self.assertEqual(items["triggers"].details, ["«Заявки»: токен отозван"])
        self.assertFalse(items["stuck_runs"].ok)
        self.assertTrue(items["failed_runs"].ok)  # ошибки пользователей — не поломка сервиса
        self.assertIn("3", items["failed_runs"].message)

    async def test_no_database_skips_queries(self) -> None:
        service, executions = _service(postgres=False, consumers=None)
        items = {i.key: i for i in await service.run()}
        self.assertFalse(items["postgres"].ok)
        self.assertFalse(items["executor"].ok)
        self.assertNotIn("triggers", items)
        executions.health_counts.assert_not_called()


if __name__ == "__main__":
    unittest.main()
