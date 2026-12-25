"""Acceptance of «Действия на сайте» (0.16.0): the criteria «Готово, когда» of TZ-browser.md.

The site is the mock (``http://site.stand:8082``, mock.py); Telegram and OpenRouter are the mock
too. The browser runs in the ``browser`` service of the stand. Prints OK/FAIL per check.
The check «браузер остановлен» is acceptance_browser_down.py (run.sh stops the service for it).
"""

import asyncio
import sys
from typing import Any

from redis.asyncio import Redis

from acceptance_lib import (
    CHAT, PAYLOAD, TOKEN_A2, User, edge, mock_state, node, report, results, run, setup_users,
)

SITE = "http://site.stand:8082/"
SECRET = "Пароль-777"
INTERVAL = {"every": 30, "unit": "minutes"}


async def credential(user: User, type_: str, name: str, data: dict[str, Any]) -> str:
    """Credential of the type: an existing one of the user, or a new one."""
    for item in await user.call("GET", "/credentials"):
        if item["type"] == type_ and (type_ != "telegram_bot" or item["name"] == name):
            return str(item["id"])
    return str((await user.call("POST", "/credentials", json={"type": type_, "name": name, "data": data}))["id"])


async def test_run(user: User, aid: str, wait_s: int = 120) -> dict[str, Any]:
    r = await user.call("POST", f"/automations/{aid}/test-run", json={"source": "draft", "trigger_payload": PAYLOAD})
    ex: dict[str, Any] = {}
    for _ in range(wait_s):
        ex = await user.call("GET", f"/executions/{r['execution_id']}")
        if ex["status"] in ("success", "failed"):
            break
        await asyncio.sleep(1)
    return ex


def step(ex: dict[str, Any], node_id: str) -> dict[str, Any]:
    return next((s for s in ex.get("steps", []) if s["node_id"] == node_id), {})


def actions(nid: str, steps: list[dict[str, Any]], **extra: Any) -> dict[str, Any]:
    return node(nid, "browser.actions", {"steps": steps, **extra})


SCENARIO = [
    {"kind": "open", "url": SITE},
    {"kind": "click", "text": "Показать"},
    {"kind": "wait", "seconds": 3},
    {"kind": "type", "field": "Имя", "value": "Аня"},
    {"kind": "type", "field": "Город", "value": SECRET, "hide": True},
    {"kind": "click", "text": "Отправить"},
    {"kind": "screenshot"},
]


async def main() -> None:
    a, _, _ = await setup_users()
    redis = Redis(host="redis", port=6379, password="redispass")
    bot = await credential(a, "telegram_bot", "Бот крипто", {"token": TOKEN_A2})  # тот же бот, что у acceptance_crypto
    ai = await credential(a, "openrouter", "OpenRouter", {"api_key": "sk-or-v1-" + "a1" * 20})
    trigger = node("n1", "schedule.interval", INTERVAL)
    send = lambda nid, text: node(nid, "telegram.send_message", {  # noqa: E731
        "credential_id": bot, "chat_id": str(CHAT), "text": text})
    photo = lambda nid, ref: node(nid, "telegram.send_photo", {  # noqa: E731
        "credential_id": bot, "chat_id": str(CHAT), "photo": ref, "caption": "Скрин"})

    # ── 1. нажать, ждать, вписать, нажать; текст и скриншот в Telegram ──
    async def full() -> str:
        aid = await a.automation("Сайт: полный сценарий", [
            trigger, actions("n2", SCENARIO), send("n3", "{{ n2.text }}"), photo("n4", "{{ n2.screenshot }}"),
        ], [edge("n1", "n2"), edge("n2", "n3"), edge("n3", "n4")], activate=False)
        ex = await test_run(a, aid)
        out = step(ex, "n2").get("output") or {}
        sent = (await mock_state())["sent"]
        text = next((m for m in sent if m["method"] == "sendMessage" and "Привет, Аня" in m["text"]), None)
        shot = next((m for m in sent if m["method"] == "sendPhoto" and m["photo"] == "<file:jpeg>"), None)
        report("Действия на сайте: «Показать» → ждать → «Аня» → «Отправить»: в тексте «Привет, Аня» и «Секрет 42»",
               ex["status"] == "success" and out.get("ok") is True and "Секрет 42" in out.get("text", "")
               and text is not None, f"status={ex['status']} error={ex.get('error')} ok={out.get('ok')}")
        report("Скриншот шага уходит в Telegram файлом (JPEG)", shot is not None,
               f"screenshot={out.get('screenshot')}")
        typed = (step(ex, "n2").get("input") or {}).get("steps", [{}] * 5)[4].get("value")
        report("«Скрыть значение в истории»: вместо значения •••", typed == "•••", f"value={typed!r}")
        left = [k async for k in redis.scan_iter(match=f"shot:{ex['id']}:*")]
        report("После запуска скриншотов в Redis нет", not left, f"keys={left}")
        report("Картинка с внутреннего адреса на странице не загрузилась", (await mock_state())["pixel"] == 0,
               f"pixel={(await mock_state())['pixel']}")
        return str(ex["id"])

    first = await run("Полный сценарий", full())

    # ── 2. ИИ смотрит на скриншот; бот для этого не нужен ──
    async def ai_shot() -> None:
        before = len((await mock_state())["or_requests"])
        aid = await a.automation("Сайт: ИИ по скриншоту", [
            trigger, actions("n2", [{"kind": "open", "url": SITE}, {"kind": "screenshot", "full_page": True}]),
            node("n3", "ai.ask", {"credential_id": ai, "model": "openai/gpt-4o-mini",
                                  "prompt": "Что на странице?", "photo_file_id": "{{ n2.screenshot }}"}),
        ], [edge("n1", "n2"), edge("n2", "n3")], activate=False)
        ex = await test_run(a, aid)
        asked = (await mock_state())["or_requests"][before:]
        report("«Запрос к ИИ» со скриншотом: картинка ушла в модель, бот в схеме не нужен",
               ex["status"] == "success" and any(r["has_image"] for r in asked),
               f"status={ex['status']} error={ex.get('error')}")

    await run("ИИ по скриншоту", ai_shot())

    # ── 3. нет надписи → выход «Ошибка», номер шага, снимок ошибки ──
    async def missing() -> None:
        aid = await a.automation("Сайт: нет надписи", [
            trigger, actions("n2", [{"kind": "open", "url": SITE}, {"kind": "click", "text": "Войти"}]),
            send("n3", "Ошибка: {{ n2.error }}"), photo("n4", "{{ n2.error_screenshot }}"), send("n5", "Успех"),
        ], [edge("n1", "n2"), edge("n2", "n3", "error"), edge("n3", "n4"), edge("n2", "n5")], activate=False)
        ex = await test_run(a, aid)
        s2 = step(ex, "n2")
        out = s2.get("output") or {}
        sent = (await mock_state())["sent"]
        report("Нет надписи «Войти»: выход «Ошибка», failed_step=2, понятная причина",
               ex["status"] == "success" and s2.get("port") == "error" and out.get("failed_step") == 2
               and out.get("error") == "Шаг 2: на странице нет надписи «Войти»"
               and any("Ошибка: Шаг 2" in m["text"] for m in sent),
               f"port={s2.get('port')} out={ {k: out.get(k) for k in ('failed_step', 'error')} }")
        report("Снимок момента ошибки уходит в Telegram на ветке ошибки",
               bool(out.get("error_screenshot")) and step(ex, "n4").get("status") == "success",
               f"n4={step(ex, 'n4').get('status')} {step(ex, 'n4').get('error')}")

    await run("Нет надписи", missing())

    # ── 4. внутренняя сеть сервера закрыта ──
    async def internal() -> None:
        for url in ("http://backend:5003/api/v1/system/health", "http://127.0.0.1:5003/"):
            aid = await a.automation(f"Сайт: {url}", [
                trigger, actions("n2", [{"kind": "open", "url": url}], on_error="fail"),
            ], [edge("n1", "n2")], activate=False)
            ex = await test_run(a, aid)
            report(f"Внутренний адрес {url} → «внутренняя сеть»",
                   ex["status"] == "failed" and "внутренняя сеть" in (ex.get("error") or ""), f"error={ex.get('error')}")

    await run("Внутренняя сеть", internal())

    # ── 5. снимок другого запуска не отдаётся ──
    async def foreign() -> None:
        aid = await a.automation("Сайт: чужой снимок", [trigger, photo("n2", f"shot:{first}:1")],
                                 [edge("n1", "n2")], activate=False)
        ex = await test_run(a, aid)
        report("Ссылка на снимок другого запуска → «Скриншот из другого запуска»",
               ex["status"] == "failed" and "другого запуска" in (ex.get("error") or ""), f"error={ex.get('error')}")

    if first:
        await run("Чужой снимок", foreign())

    await redis.aclose()
    failed = [r for r in results if not r["ok"]]
    print(f"\nИтого: {len(results) - len(failed)}/{len(results)}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    asyncio.run(main())
