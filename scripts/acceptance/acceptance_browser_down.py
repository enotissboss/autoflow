"""«Действия на сайте» при остановленном сервисе browser (run.sh останавливает его перед запуском).

Блок повторяется (RetryableError) и запуск падает с «Браузер сейчас недоступен».
"""

import asyncio
import sys

from acceptance_browser import INTERVAL, SITE, actions, test_run
from acceptance_lib import edge, node, report, results, setup_users


async def main() -> None:
    a, _, _ = await setup_users()
    aid = await a.automation("Сайт: браузер остановлен", [
        node("n1", "schedule.interval", INTERVAL), actions("n2", [{"kind": "open", "url": SITE}]),
    ], [edge("n1", "n2")], activate=False)
    ex = await test_run(a, aid)
    s2 = next((s for s in ex.get("steps", []) if s["node_id"] == "n2"), {})
    report("Сервис browser остановлен → «Браузер сейчас недоступен» после повторов",
           ex["status"] == "failed" and "Браузер сейчас недоступен" in (ex.get("error") or "")
           and s2.get("attempts", 0) >= 2, f"error={ex.get('error')} attempts={s2.get('attempts')}")
    sys.exit(0 if all(r["ok"] for r in results) else 1)


if __name__ == "__main__":
    asyncio.run(main())
