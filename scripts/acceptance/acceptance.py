"""MVP acceptance (stage 14, Р16): scenarios 1–7 of the plan through the HTTP API of the stand.

Telegram, Google and OpenRouter are the mock (mock.py); users and sessions are created directly
in the stand's Postgres/Redis (no login bot). Prints OK/FAIL per check; exit code 1 if any failed.
"""

import asyncio
import json
import sys
import time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from acceptance_lib import (  # noqa: F401
    CHAT, PAYLOAD, TOKEN_A, TOKEN_B, TZ, User, edge, google_key, mock_state, node, report, results,
    run, setup_users, tg_message, tg_reaction, wait_polled, wait_sent,
)


async def main() -> None:
    a, b, db = await setup_users()
    await a.call("GET", "/auth/me")

    # ── подключения ──
    bot_a = (await a.call("POST", "/credentials", json={"type": "telegram_bot", "name": "Бот А", "data": {"token": TOKEN_A}}))["id"]
    google = (await a.call("POST", "/credentials", json={"type": "google_service_account", "name": "Google",
                                                          "data": {"key_json": json.dumps(google_key())}}))["id"]
    orouter = (await a.call("POST", "/credentials", json={"type": "openrouter", "name": "OpenRouter",
                                                           "data": {"api_key": "sk-or-v1-" + "a1" * 20}}))["id"]
    bad = await a.http.post("/credentials", json={"type": "openrouter", "name": "x", "data": {"api_key": "sk-or-v1-bad" + "x" * 30}})
    report("Подключения: бот, Google, OpenRouter создаются; неверный ключ OpenRouter → 422",
           bad.status_code == 422, f"bad key → {bad.status_code}")
    test = await a.call("POST", f"/credentials/{bot_a}/test")
    report("Проверка подключения бота", test["ok"], test["message"])

    now = datetime.now(ZoneInfo(TZ))
    soon = (now + timedelta(minutes=2)).strftime("%H:%M")
    send = lambda nid, text, **kw: node(nid, "telegram.send_message", {"credential_id": bot_a, "chat_id": str(CHAT), "text": text, **kw})  # noqa: E731

    # ── 1. Расписание 09:00 / 13:00 / 18:00 (+ ближайшая минута) → сообщение в группу ──
    async def s1() -> None:
        await a.automation("1. Расписание", [
            node("n1", "schedule.daily", {"times": ["09:00", "13:00", "18:00", soon], "timezone": TZ, "weekdays": [1, 2, 3, 4, 5, 6, 7]}, 2),
            send("n2", "Плановое напоминание {{ n1.time }}"),
        ], [edge("n1", "n2")])
    await run("1. Расписание", s1())

    # ── 4. По расписанию: таблица → содержимое в сообщении ──
    async def s4() -> None:
        await a.automation("4. Таблица по расписанию", [
            node("n1", "schedule.daily", {"times": [soon], "timezone": TZ, "weekdays": [1, 2, 3, 4, 5, 6, 7]}, 2),
            node("n2", "google_sheets.read_range", {"credential_id": google, "spreadsheet": "https://docs.google.com/spreadsheets/d/1AbcDefGhiJklMnoPqrStuVwxyz0123/edit", "range": "Лист1!A1:B3"}),
            send("n3", "Остатки:\n{{ n2.text }}"),
        ], [edge("n1", "n2"), edge("n2", "n3")])
    await run("4. Таблица", s4())

    # ── 2. «отчёт» → ответ ──
    async def s2() -> None:
        await a.automation("2. Отчёт", [
            node("n1", "telegram.message_received", {"credential_id": bot_a, "chat_ids": [CHAT], "content": "text", "condition": "contains", "text": "отчёт"}, 2),
            send("n2", "Отчёт для {{ n1.message.from.first_name }}: всё в порядке", reply_to_trigger=True),
        ], [edge("n1", "n2")])
    await run("2. Отчёт (создание)", s2())

    # ── 3. Фото → ИИ описывает → ответ ──
    async def s3() -> None:
        await a.automation("3. Фото в ИИ", [
            node("n1", "telegram.message_received", {"credential_id": bot_a, "chat_ids": [CHAT], "content": "photo"}, 2),
            node("n2", "ai.ask", {"credential_id": orouter, "model": "openai/gpt-4o-mini", "prompt": "Опиши фото {{ n1.text }}", "photo_file_id": "{{ n1.photo.file_id }}"}),
            send("n3", "{{ n2.text }}"),
        ], [edge("n1", "n2"), edge("n2", "n3")])
    await run("3. Фото (создание)", s3())

    # ── 5. Сообщение → реакция → 👍 / 👎 / время вышло ──
    async def s5() -> None:
        await a.automation("5. Реакция", [
            node("n1", "telegram.message_received", {"credential_id": bot_a, "chat_ids": [CHAT], "content": "text", "condition": "equals", "text": "голосование"}, 2),
            send("n2", "Ставьте реакцию 👍 или 👎"),
            node("n3", "telegram.wait_reaction", {"credential_id": bot_a, "chat_id": "{{ n1.message.chat.id }}", "message_id": "{{ n2.message_id }}", "emojis": ["👍", "👎"], "timeout_minutes": 1}),
            node("n4", "condition.text_contains", {"value": "{{ n3.emoji }}", "contains": "👍"}),
            send("n5", "Принято 👍"),
            send("n6", "Отклонено 👎"),
            send("n7", "Время вышло"),
        ], [edge("n1", "n2"), edge("n2", "n3"), edge("n3", "n4", "reaction"), edge("n3", "n7", "timeout"),
            edge("n4", "n5", "true"), edge("n4", "n6", "false")])
    await run("5. Реакция (создание)", s5())

    # ── 6. Вопрос → ответ человека → ИИ → результат в чат ──
    async def s6() -> None:
        await a.automation("6. Вопрос в ИИ", [
            node("n1", "telegram.message_received", {"credential_id": bot_a, "chat_ids": [CHAT], "content": "text", "condition": "equals", "text": "вопрос"}, 2),
            send("n2", "Какой у вас вопрос?"),
            node("n3", "telegram.wait_message", {"credential_id": bot_a, "chat_id": "{{ n1.message.chat.id }}", "from_user_id": "{{ n1.message.from.id }}", "content": "text", "timeout_minutes": 2}),
            node("n4", "ai.ask", {"credential_id": orouter, "model": "meta-llama/llama-3.3-70b-instruct:free", "system": "Кратко", "prompt": "Ответь: {{ n3.text }}"}),
            send("n5", "{{ n4.text }}"),
            send("n6", "Не дождались вопроса"),
        ], [edge("n1", "n2"), edge("n2", "n3"), edge("n3", "n4", "received"), edge("n3", "n6", "timeout"), edge("n4", "n5")])
    await run("6. Вопрос (создание)", s6())

    await wait_polled(TOKEN_A)

    async def check2() -> None:
        t = time.time()
        msg = await tg_message(TOKEN_A, "Пришли, пожалуйста, ОТЧЁТ")
        m = await wait_sent(lambda m: m["text"].startswith("Отчёт для"), 30, t)
        await tg_message(TOKEN_A, "просто привет")
        await asyncio.sleep(6)
        extra = [x for x in (await mock_state())["sent"] if x["at"] >= t and x["text"].startswith("Отчёт для")]
        report("2. «отчёт» → ответ (ответом на сообщение, без регистра; «привет» не запускает)",
               bool(m) and m["reply_to"] == msg["message_id"] and len(extra) == 1, json.dumps(m, ensure_ascii=False) if m else "нет ответа")
    await run("2. Отчёт", check2())

    async def check3() -> None:
        t = time.time()
        await tg_message(TOKEN_A, "", photo=True)
        m = await wait_sent(lambda m: m["text"].startswith("На фото"), 40, t)
        req = [r for r in (await mock_state())["or_requests"] if r["has_image"]]
        report("3. Фото → ИИ описывает → ответ", bool(m) and bool(req) and req[-1]["usage"] == {"include": True},
               (m or {}).get("text", "нет ответа") + f"; запросов с фото в ИИ: {len(req)}")
    await run("3. Фото", check3())

    async def vote(emoji: str | None, expect: str, timeout: float) -> bool:
        t = time.time()
        await tg_message(TOKEN_A, "голосование")
        ask = await wait_sent(lambda m: m["text"].startswith("Ставьте реакцию"), 30, t)
        if not ask:
            return False
        if emoji:
            await asyncio.sleep(3)
            await tg_reaction(TOKEN_A, ask["message_id"], emoji)
        return bool(await wait_sent(lambda m: m["text"] == expect, timeout, t))

    async def check5() -> None:
        up = await vote("👍", "Принято 👍", 40)
        down = await vote("👎", "Отклонено 👎", 40)
        report("5a. Реакция 👍 → ветка «Принято»", up)
        report("5b. Реакция 👎 → ветка «Отклонено»", down)
    await run("5. Реакция", check5())

    async def check6() -> None:
        t = time.time()
        await tg_message(TOKEN_A, "вопрос", user_id=222)
        ask = await wait_sent(lambda m: m["text"] == "Какой у вас вопрос?", 30, t)
        await asyncio.sleep(3)
        await tg_message(TOKEN_A, "Чужой текст", user_id=333)
        await tg_message(TOKEN_A, "Сколько стоит чай?", user_id=222)
        m = await wait_sent(lambda m: m["text"].startswith("ИИ-ответ на: Ответь: Сколько стоит чай"), 40, t)
        report("6. Вопрос → ответ (от того же человека) → ИИ → результат в чат", bool(ask) and bool(m),
               (m or {}).get("text", "нет ответа"))
    await run("6. Вопрос", check6())

    # ── 7. Второй пользователь: 5 автоматизаций, чужое подключение ──
    async def check7() -> None:
        dup = await b.http.post("/credentials", json={"type": "telegram_bot", "name": "Чужой бот", "data": {"token": TOKEN_A}})
        report("7a. Бот, уже подключённый другим пользователем, второй раз не подключается (409)", dup.status_code == 409, str(dup.status_code))
        bot_b = (await b.call("POST", "/credentials", json={"type": "telegram_bot", "name": "Бот Б", "data": {"token": TOKEN_B}}))["id"]
        for i in range(1, 6):
            await b.automation(f"Б-{i}", [
                node("n1", "telegram.message_received", {"credential_id": bot_b, "chat_ids": [CHAT], "content": "text", "condition": "equals", "text": f"команда {i}"}, 2),
                node("n2", "telegram.send_message", {"credential_id": bot_b, "chat_id": str(CHAT), "text": f"Б ответ {i}"}),
            ], [edge("n1", "n2")])
        lst_b = await b.call("GET", "/automations", params={"limit": 50})
        lst_a = await a.call("GET", "/automations", params={"limit": 50})
        names_b = {x["name"] for x in lst_b["items"]}
        report("7b. У каждого пользователя свои автоматизации (Б: 5, А: ≥5, чужих не видно)",
               len(lst_b["items"]) == 5 and all(n.startswith("Б-") for n in names_b) and lst_a["total"] >= 5,
               f"Б={len(lst_b['items'])}, А={lst_a['total']}")
        await wait_polled(TOKEN_B)
        t = time.time()
        await tg_message(TOKEN_B, "команда 3")
        m = await wait_sent(lambda m: m["text"] == "Б ответ 3", 30, t)
        report("7c. Автоматизация пользователя Б срабатывает от своего бота", bool(m))
        # Чужое подключение в схеме
        a2 = await b.call("POST", "/automations", json={"name": "Б-чужое"})
        graph = {"schema_version": 1, "nodes": [
            node("n1", "telegram.message_received", {"credential_id": bot_a, "chat_ids": [], "content": "any"}, 2)], "edges": []}
        draft = await b.http.put(f"/automations/{a2['id']}/draft", json={"graph": graph, "base_revision": a2["draft"]["revision"]})
        pub = await b.http.post(f"/automations/{a2['id']}/publish")
        spend = await b.http.get(f"/credentials/{orouter}/ai-spending")
        test_other = await b.http.post(f"/credentials/{bot_a}/test")
        report("7d. Чужое подключение использовать нельзя (публикация 422, чужие расходы/проверка 404)",
               pub.status_code == 422 and spend.status_code == 404 and test_other.status_code == 404,
               f"draft={draft.status_code} publish={pub.status_code} ai-spending={spend.status_code} test={test_other.status_code}; "
               + (pub.json().get("message", "") if pub.content else ""))
        await b.call("DELETE", f"/automations/{a2['id']}")
    await run("7. Два пользователя", check7())

    # ── Расходы на ИИ и модели ──
    async def check_ai() -> None:
        s = await a.call("GET", f"/credentials/{orouter}/ai-spending", params={"refresh": "true"})
        models = await a.call("GET", "/ai/models")
        report("ИИ: расходы ключа и автоматизаций, список моделей",
               s["key"] is not None and s["credits"]["balance"] == 18.5 and s["automations_requests"] >= 2
               and abs(s["automations_total"] - 0.00042 * s["automations_requests"]) < 1e-9 and len(models) == 2,
               f"запросов={s['automations_requests']}, $={s['automations_total']}, по автоматизациям={[x['automation_name'] for x in s['automations']]}")
    await run("ИИ", check_ai())

    # ── Тестовый запуск: добавить строку в таблицу (блок этапа 11) ──
    async def check_append() -> None:
        aid = await a.automation("Добавить строку", [
            node("n1", "schedule.daily", {"times": ["09:00"], "timezone": TZ, "weekdays": [1]}, 2),
            node("n2", "google_sheets.append_row", {"credential_id": google, "spreadsheet": "1AbcDefGhiJklMnoPqrStuVwxyz0123", "sheet": "Лист1", "values": ["Чай", "7", "{{ n1.time }}"]}),
        ], [edge("n1", "n2")], activate=False)
        r = await a.call("POST", f"/automations/{aid}/test-run", json={"source": "draft", "trigger_payload": PAYLOAD})
        ex = None
        for _ in range(30):
            ex = await a.call("GET", f"/executions/{r['execution_id']}")
            if ex["status"] in ("success", "failed"):
                break
            await asyncio.sleep(1)
        appended = (await mock_state())["appended"]
        report("Тестовый запуск «Добавить строку» в Google Таблицу", ex["status"] == "success" and bool(appended),
               f"{ex['status']} {ex.get('error') or ''} {appended[-1] if appended else ''}")
        # Ошибка Google — понятный текст в истории
        aid2 = await a.automation("Нет таблицы", [
            node("n1", "schedule.daily", {"times": ["09:00"], "timezone": TZ, "weekdays": [1]}, 2),
            node("n2", "google_sheets.read_range", {"credential_id": google, "spreadsheet": "missing0000000000000000000", "range": "A1:B2"}),
        ], [edge("n1", "n2")], activate=False)
        r = await a.call("POST", f"/automations/{aid2}/test-run", json={"source": "draft", "trigger_payload": PAYLOAD})
        for _ in range(30):
            ex = await a.call("GET", f"/executions/{r['execution_id']}")
            if ex["status"] in ("success", "failed"):
                break
            await asyncio.sleep(1)
        report("Ошибка внешнего сервиса — запуск failed с понятным текстом", ex["status"] == "failed" and bool(ex.get("error")), ex.get("error") or "")
    await run("Таблица: добавить строку", check_append())

    # ── 5c. Без реакции — «Время вышло» (ожидание 1 мин + проверка сроков) ──
    async def check5c() -> None:
        ok = await vote(None, "Время вышло", 150)
        report("5c. Без реакции → «Время вышло»", ok)
    await run("5c. Время вышло", check5c())

    # ── 1 и 4: сработало ли расписание ──
    async def check_schedule() -> None:
        s1 = await wait_sent(lambda m: m["text"].startswith("Плановое напоминание"), 200)
        s4 = await wait_sent(lambda m: m["text"].startswith("Остатки:"), 30)
        report("1. Расписание → сообщение в группу", bool(s1), (s1 or {}).get("text", f"нет сообщения (ждали {soon})"))
        report("4. По расписанию: таблица → содержимое в сообщении", bool(s4) and "Чай | 12" in (s4 or {}).get("text", ""),
               (s4 or {}).get("text", "нет сообщения").replace("\n", " / "))
    await run("Расписание", check_schedule())

    # ── История запусков ──
    async def check_history() -> None:
        page = await a.call("GET", "/executions", params={"limit": 100})
        statuses: dict[str, int] = {}
        for e in page["items"]:
            statuses[e["status"]] = statuses.get(e["status"], 0) + 1
        failed = [f"{e['automation_name']}: {e.get('error')}" for e in page["items"] if e["status"] == "failed" and e["automation_name"] != "Нет таблицы"]
        report("История запусков: всё, кроме намеренной ошибки, успешно", not failed and statuses.get("running", 0) == 0,
               f"{statuses}; ошибки: {failed}")
    await run("История", check_history())

    print("RESULT_JSON " + json.dumps(results, ensure_ascii=False))
    await db.close()


asyncio.run(main())
sys.exit(0 if all(r["ok"] for r in results) else 1)
