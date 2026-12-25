"""Acceptance of the «Крипто» blocks (0.15.0): 4 reference automations of ggl-sheets-controler.

1. «Контроль балансов» (check_red_ballance): sheet → balances → below the minimum → alert.
2. «Движения по кошелькам» (red_wallet_tx): sheet → transfers new since the last run ≥ limit.
3. «Проверка перевода по скрину» (contour_transfer): photo → AI → fields → wait for the transfer.
4. «Мультисиг» (multisig_check): sheet → signers of TRON wallets < 3 → alert; USDT blacklist.

Telegram, Google, OpenRouter, Tronscan, TronGrid, Etherscan and blockchain.info are the mock
(mock.py): its wallets, balances and transfers are known. Prints OK/FAIL per check.
"""

import asyncio
import json
import sys
import time
from typing import Any

import httpx

from acceptance_lib import (
    CHAT, MOCK, PAYLOAD, TOKEN_A2, TZ, User, edge, google_key, mock_state, node, report, results,
    run, setup_users, tg_message, wait_polled, wait_sent,
)

TRONSCAN_KEY = "stand-tronscan-key-0001"
ETHERSCAN_KEY = "STANDETHERSCANKEY0001"
TRON_A, TRON_B = "TDYj4uFFjCGri19QHFtoYESpxYehVX6eWa", "TXLF97ZQkLzk5g7AeTXFMzgAZ3nQnQi2Lf"
ETH_A = "0x28C6c06298d514Db089934071355E5743bf21d60"
BTC_A = "bc1qgdjqv0av3q56jvd82tkdjpy7gdp9ut8tlqmgrpmv24sq90ecnvqqjwvw97"
WALLETS_SHEET = "wallets00000000000000000000"
MULTISIG_SHEET = "multisig0000000000000000000"


async def transfer(network: str, address: str, asset: str, amount: str, incoming: bool,
                   counterparty: str, ago_s: float = 0) -> dict[str, Any]:
    async with httpx.AsyncClient() as c:
        r = await c.post(f"{MOCK}/chain/transfer", json={
            "network": network, "address": address, "asset": asset, "amount": amount,
            "incoming": incoming, "counterparty": counterparty, "ago_s": ago_s})
        return r.json()


async def credential(user: User, type_: str, name: str, data: dict[str, Any]) -> str:
    """Credential of the type: an existing one of the user, or a new one."""
    for item in await user.call("GET", "/credentials"):
        if item["type"] == type_ and (type_ != "telegram_bot" or item["name"] == name):
            return str(item["id"])
    return str((await user.call("POST", "/credentials", json={"type": type_, "name": name, "data": data}))["id"])


async def test_run(user: User, aid: str) -> dict[str, Any]:
    r = await user.call("POST", f"/automations/{aid}/test-run", json={"source": "draft", "trigger_payload": PAYLOAD})
    ex: dict[str, Any] = {}
    for _ in range(90):
        ex = await user.call("GET", f"/executions/{r['execution_id']}")
        if ex["status"] in ("success", "failed"):
            break
        await asyncio.sleep(1)
    return ex


def step(ex: dict[str, Any], node_id: str) -> dict[str, Any]:
    return next((s for s in ex.get("steps", []) if s["node_id"] == node_id), {})


async def main() -> None:
    a, _, db = await setup_users()

    # ── подключения ──
    async def creds() -> dict[str, str]:
        bad = await a.http.post("/credentials", json={"type": "tronscan", "name": "x", "data": {"api_key": "wrong-key-000000000"}})
        bad_eth = await a.http.post("/credentials", json={"type": "etherscan", "name": "x", "data": {"api_key": "WRONGKEY000000000"}})
        ids = {
            "tron": await credential(a, "tronscan", "Tronscan", {"api_key": TRONSCAN_KEY}),
            "eth": await credential(a, "etherscan", "Etherscan", {"api_key": ETHERSCAN_KEY}),
            "google": await credential(a, "google_service_account", "Google", {"key_json": json.dumps(google_key())}),
            "ai": await credential(a, "openrouter", "OpenRouter", {"api_key": "sk-or-v1-" + "a1" * 20}),
            "bot": await credential(a, "telegram_bot", "Бот крипто", {"token": TOKEN_A2}),
        }
        report("Подключения Tronscan и Etherscan: верный ключ принят, неверный → 422",
               bad.status_code == 422 and bad_eth.status_code == 422, f"tronscan={bad.status_code} etherscan={bad_eth.status_code}")
        return ids
    c = await run("Подключения", creds())
    if c is None:
        return
    keys = {"tronscan_credential_id": c["tron"], "etherscan_credential_id": c["eth"]}
    sheet = lambda nid, sid, rng: node(nid, "google_sheets.read_range", {  # noqa: E731
        "credential_id": c["google"], "spreadsheet": sid, "range": rng, "header_row": True})
    send = lambda nid, text, **kw: node(nid, "telegram.send_message", {  # noqa: E731
        "credential_id": c["bot"], "chat_id": str(CHAT), "text": text, **kw})
    every30 = node("n1", "schedule.interval", {"every": 30, "unit": "minutes", "timezone": TZ})

    # ── 1. Контроль балансов ──
    async def e1() -> None:
        aid = await a.automation("Э1. Контроль балансов", [
            every30,
            sheet("n2", WALLETS_SHEET, "Кошельки!A1:E10"),
            node("n3", "crypto.balance", {**keys, "rows": "{{ n2.rows }}", "address_field": "Кошелёк", "asset_field": "Валюта"}),
            node("n4", "transform.filter_list", {"items": "{{ n3.items }}", "field": "balance", "operator": "lt", "value_field": "row.Мин баланс"}),
            node("n5", "condition.number", {"value": "{{ n4.count }}", "operator": "gt", "number": "0"}),
            node("n6", "transform.format_list", {
                "items": "{{ n4.items }}", "header": "🚨 НЕДОСТАТОЧНО СРЕДСТВ ({{ n4.count }} из {{ n3.count }})",
                "template": "{{ item.row.Описание }}: {{ item.balance }} {{ item.asset }} (мин. {{ item.row.Мин баланс }}) {{ item.url }}",
                "footer": "@treasurer"}),
            send("n7", "{{ n6.text }}"),
        ], [edge("n1", "n2"), edge("n2", "n3"), edge("n3", "n4"), edge("n4", "n5"), edge("n5", "n6", "true"), edge("n6", "n7")],
            activate=False)
        t = time.time()
        ex = await test_run(a, aid)
        m = await wait_sent(lambda m: "НЕДОСТАТОЧНО СРЕДСТВ" in m["text"], 10, t)
        text = (m or {}).get("text", "")
        ok = (ex.get("status") == "success" and m is not None
              and text.startswith("🚨 НЕДОСТАТОЧНО СРЕДСТВ")
              and f"TRON <касса>: 250.5 USDT (мин. 1 000) https://tronscan.org/#/address/{TRON_A}" in text
              and "Bitcoin: 0.25 BTC (мин. 0,5)" in text and "Ethereum" not in text
              and "TRON запас" not in text and "(2 из 4)" in text and text.endswith("@treasurer"))
        report("Э1. Контроль балансов: TRON, Ethereum, Bitcoin из таблицы → ниже минимума → алерт", ok,
               f"{ex.get('status')} {ex.get('error') or ''} | {text}".replace("\n", " / "))
    await run("Э1", e1())

    # ── 4. Мультисиг и блокировка USDT ──
    async def e4() -> None:
        aid = await a.automation("Э4. Мультисиг", [
            every30,
            sheet("n2", MULTISIG_SHEET, "Мультисиг!A1:B10"),
            node("n3", "crypto.wallet_check", {**keys, "rows": "{{ n2.rows }}", "address_field": "Кошелёк", "check": "multisig"}),
            node("n4", "transform.filter_list", {"items": "{{ n3.items }}", "field": "signers", "operator": "lt", "value": "3"}),
            node("n5", "condition.number", {"value": "{{ n4.count }}", "operator": "gt", "number": "0"}),
            node("n6", "transform.format_list", {"items": "{{ n4.items }}", "header": "⚠️ Нет мультисига:",
                                                 "template": "{{ item.row.Описание }} — подписантов {{ item.signers }}"}),
            send("n7", "{{ n6.text }}"),
        ], [edge("n1", "n2"), edge("n2", "n3"), edge("n3", "n4"), edge("n4", "n5"), edge("n5", "n6", "true"), edge("n6", "n7")],
            activate=False)
        t = time.time()
        ex = await test_run(a, aid)
        m = await wait_sent(lambda m: m["text"].startswith("⚠️ Нет мультисига"), 10, t)
        text = (m or {}).get("text", "")
        report("Э4. Мультисиг: кошелёк с 1 подписантом → алерт, с 3 — нет", ex.get("status") == "success"
               and "Биржа — подписантов 1" in text and "Казна" not in text, text.replace("\n", " / "))

        aid2 = await a.automation("Э4б. Блокировка USDT", [
            every30,
            node("n2", "crypto.wallet_check", {**keys, "address": TRON_B, "check": "usdt_blacklist"}),
            node("n3", "crypto.wallet_check", {**keys, "address": ETH_A, "check": "usdt_blacklist"}),
        ], [edge("n1", "n2"), edge("n2", "n3")], activate=False)
        ex = await test_run(a, aid2)
        tron, eth = step(ex, "n2").get("output") or {}, step(ex, "n3").get("output") or {}
        report("Э4б. Блокировка USDT: TRON-кошелёк в чёрном списке, Ethereum — нет",
               (tron.get("items") or [{}])[0].get("blacklisted") is True
               and (eth.get("items") or [{}])[0].get("blacklisted") is False, f"{ex.get('status')} {ex.get('error') or ''}")
    await run("Э4", e4())

    # ── 2. Движения по кошелькам (настоящие запуски: триггер — команда в чате) ──
    async def e2() -> None:
        await a.automation("Э2. Движения по кошелькам", [
            node("n1", "telegram.message_received", {"credential_id": c["bot"], "chat_ids": [CHAT], "content": "text",
                                                     "condition": "equals", "text": "проверь переводы"}, 2),
            sheet("n2", WALLETS_SHEET, "Кошельки!A1:E10"),
            node("n3", "crypto.transfers", {**keys, "rows": "{{ n2.rows }}", "address_field": "Кошелёк", "asset_field": "Валюта",
                                            "period": "new", "direction": "any", "min_amount_field": "Лимит"}),
            node("n4", "condition.number", {"value": "{{ n3.count }}", "operator": "gt", "number": "0"}),
            node("n5", "transform.format_list", {"items": "{{ n3.items }}", "header": "Движения по кошелькам:",
                                                 "template": "{{ item.direction }} {{ item.amount }} {{ item.asset }} {{ item.row.Описание }} ↔ {{ item.counterparty }}"}),
            send("n6", "{{ n5.text }}"),
            send("n7", "Новых движений нет (первый запуск: {{ n3.first_run }})"),
        ], [edge("n1", "n2"), edge("n2", "n3"), edge("n3", "n4"), edge("n4", "n5", "true"), edge("n5", "n6"),
            edge("n4", "n7", "false")])
        await wait_polled(TOKEN_A2)
        await transfer("tron", TRON_A, "USDT", "900", True, TRON_B, ago_s=60)  # до первого запуска — не показывается

        t = time.time()
        await tg_message(TOKEN_A2, "проверь переводы")
        first = await wait_sent(lambda m: m["text"].startswith("Новых движений нет"), 40, t)
        report("Э2a. Первый запуск только запоминает кошельки", bool(first) and "первый запуск: true" in first["text"].lower(),
               (first or {}).get("text", "нет ответа"))

        await asyncio.sleep(2)
        await transfer("tron", TRON_A, "USDT", "700", True, "TSender11111111111111111111111111")
        await transfer("ethereum", ETH_A, "USDT", "300", False, "0x" + "ab" * 20)          # ниже лимита 1 000
        await transfer("bitcoin", BTC_A, "BTC", "0.2", True, "bc1qsender000000000000000000000000000000")
        await transfer("tron", TRON_B, "TRX", "150", True, "TSender22222222222222222222222222")
        t = time.time()
        await tg_message(TOKEN_A2, "проверь переводы")
        alert = await wait_sent(lambda m: m["text"].startswith("Движения по кошелькам"), 60, t)
        text = (alert or {}).get("text", "")
        report("Э2b. Новые переводы ≥ лимита строки → алерт (меньше лимита и старые — нет)",
               bool(alert) and "in 700 USDT TRON <касса>" in text and "in 0.2 BTC Bitcoin" in text
               and "in 150 TRX TRON запас" in text and "300" not in text and "900" not in text,
               text.replace("\n", " / "))

        t = time.time()
        await tg_message(TOKEN_A2, "проверь переводы")
        again = await wait_sent(lambda m: m["text"].startswith("Новых движений нет"), 40, t)
        report("Э2c. Повторный запуск: те же переводы второй раз не приходят", bool(again) and "первый запуск: false" in again["text"].lower(),
               (again or {}).get("text", "нет ответа"))
    await run("Э2", e2())

    # ── 3. Проверка перевода по скрину ──
    async def e3() -> None:
        await a.automation("Э3. Перевод по скрину", [
            node("n1", "telegram.message_received", {"credential_id": c["bot"], "chat_ids": [CHAT], "content": "photo"}, 2),
            node("n2", "ai.ask", {"credential_id": c["ai"], "prompt": "Перепиши с фото кошелёк получателя, сумму и сеть",
                                  "photo_file_id": "{{ n1.photo.file_id }}"}),
            node("n9", "ai.extract", {"credential_id": c["ai"], "text": "{{ n2.text }}", "fields": ["wallet", "amount"]}),
            node("n3", "condition.text", {"value": "{{ n9.field_1 }}", "operator": "equals", "expected": TRON_B,
                                          "case_sensitive": True}),
            send("n4", "Жду перевод {{ n9.field_2 }} USDT на {{ n9.field_1 }}", reply_to_trigger=True),
            node("n5", "crypto.wait_transfer", {**keys, "address": "{{ n9.field_1 }}", "asset": "USDT",
                                                "amount": "{{ n9.field_2 }}", "check_every_minutes": 1, "timeout_minutes": 3}),
            send("n6", "Перелив корректный ✅ {{ n5.amount }} USDT, {{ n5.url }}", reply_to_trigger=True),
            send("n7", "Перевод не найден ❌", reply_to_trigger=True),
            send("n8", "Кошелёк не совпадает с закрепом ❌", reply_to_trigger=True),
        ], [edge("n1", "n2"), edge("n2", "n9"), edge("n9", "n3"), edge("n3", "n4", "true"), edge("n4", "n5"),
            edge("n5", "n6", "found"), edge("n5", "n7", "timeout"), edge("n3", "n8", "false")])
        await wait_polled(TOKEN_A2)
        t = time.time()
        photo = await tg_message(TOKEN_A2, "перелив", photo=True)
        wait = await wait_sent(lambda m: m["text"].startswith("Жду перевод"), 60, t)
        await asyncio.sleep(5)
        await transfer("tron", TRON_B, "USDT", "1234.5", True, "TContour111111111111111111111111")
        done = await wait_sent(lambda m: m["text"].startswith(("Перелив корректный", "Перевод не найден")), 150, t)
        text = (done or {}).get("text", "")
        report("Э3. Скрин → ИИ → поля → кошелёк совпал → ждём перевод → найден",
               bool(wait) and wait["reply_to"] == photo["message_id"] and text.startswith("Перелив корректный ✅ 1234.5 USDT"),
               f"{(wait or {}).get('text', 'нет «Жду перевод»')} → {text or 'нет ответа'}")
    await run("Э3", e3())

    # ── история: эталоны без ошибок ──
    async def history() -> None:
        page = await a.call("GET", "/executions", params={"limit": 100})
        bad = [f"{e['automation_name']}: {e.get('error')}" for e in page["items"]
               if e["automation_name"].startswith("Э") and e["status"] == "failed"]
        report("История: запуски эталонов без ошибок", not bad, "; ".join(bad))
    await run("История", history())

    print("RESULT_JSON " + json.dumps(results, ensure_ascii=False))
    await db.close()


asyncio.run(main())
sys.exit(0 if all(r["ok"] for r in results) else 1)
