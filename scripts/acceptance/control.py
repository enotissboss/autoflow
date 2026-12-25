"""Switching an automation off/on takes effect at once (control event), not at the next reconcile."""

import asyncio
import secrets
import time

import asyncpg
from redis.asyncio import Redis

import acceptance_lib as d
from allautimize.application.repositories.redis.auth import SessionRepository


async def main() -> None:
    db = await asyncpg.connect("postgresql://af:afpass@postgres:5432/af")
    uid = await db.fetchval("SELECT id FROM users WHERE telegram_id = 900001")
    token = secrets.token_urlsafe(32)
    await SessionRepository(Redis(host="redis", port=6379, password="redispass")).create(token, uid, 3600)
    a = d.User("А", token)
    page = await a.call("GET", "/automations", params={"limit": 50})
    aid = next(x["id"] for x in page["items"] if x["name"] == "2. Отчёт")

    await a.call("POST", f"/automations/{aid}/deactivate")
    await asyncio.sleep(3)
    t = time.time()
    await d.tg_message(d.TOKEN_A, "отчёт после выключения")
    off = await d.wait_sent(lambda m: m["text"].startswith("Отчёт для"), 10, t)
    print(("OK   " if off is None else "FAIL ") + "Выключенная автоматизация не отвечает через 3 с", flush=True)

    await a.call("POST", f"/automations/{aid}/activate")
    await asyncio.sleep(3)
    t = time.time()
    await d.tg_message(d.TOKEN_A, "отчёт после включения")
    on = await d.wait_sent(lambda m: m["text"].startswith("Отчёт для"), 25, t)
    print(("OK   " if on else "FAIL ") + f"Включённая снова отвечает ({(on['at'] - t) if on else 0:.1f} с)", flush=True)
    await db.close()


asyncio.run(main())
