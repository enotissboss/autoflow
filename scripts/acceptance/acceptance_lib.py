"""Helpers of the MVP acceptance (acceptance.py, control.py): users, API, mock control.

Telegram, Google and OpenRouter are the mock (mock.py); users and sessions are created directly
in the stand's Postgres/Redis (no login bot). Prints a report: scenario → OK/FAIL and details.
"""

import asyncio
import json
import secrets
import sys
import time
import traceback
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import asyncpg
import httpx
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from redis.asyncio import Redis

from allautimize.application.repositories.redis.auth import SessionRepository

API = "http://backend:5003/api/v1"
MOCK = "http://mock:8081"
CHAT = -1001234567
TOKEN_A = "1111111:" + "A" * 35
TOKEN_A2 = "1111112:" + "C" * 35
TOKEN_B = "2222222:" + "B" * 35
TZ = "Europe/Moscow"
results: list[dict[str, Any]] = []
PAYLOAD = {"scheduled_at": "2026-10-19T09:00:00+03:00", "date": "2026-10-19", "time": "09:00", "weekday": 1}


def report(name: str, ok: bool, detail: str = "") -> None:
    results.append({"scenario": name, "ok": ok, "detail": detail})
    print(("OK   " if ok else "FAIL ") + name + (" — " + detail if detail else ""), flush=True)


def node(nid: str, type_: str, settings: dict[str, Any], version: int = 1) -> dict[str, Any]:
    return {"id": nid, "type": type_, "version": version, "settings": settings, "ui": {"x": 0, "y": 0}}


def edge(src: str, dst: str, port: str = "default") -> dict[str, Any]:
    return {"id": f"e_{src}_{dst}_{port}", "source": src, "source_port": port, "target": dst}


class User:
    def __init__(self, name: str, cookie: str) -> None:
        self.name = name
        self.http = httpx.AsyncClient(
            base_url=API, cookies={"session": cookie}, headers={"Origin": "http://stand.local"}, timeout=30
        )

    async def call(self, method: str, path: str, expect: int | tuple[int, ...] = (200, 201, 202, 204), **kw: Any) -> Any:
        r = await self.http.request(method, path, **kw)
        codes = (expect,) if isinstance(expect, int) else expect
        if r.status_code not in codes:
            raise AssertionError(f"{method} {path} -> {r.status_code}: {r.text[:400]}")
        return r.json() if r.content else None

    async def automation(self, name: str, nodes: list[dict], edges: list[dict], activate: bool = True) -> str:
        a = await self.call("POST", "/automations", json={"name": name})
        aid = a["id"]
        rev = a["draft"]["revision"]
        await self.call("PUT", f"/automations/{aid}/draft",
                        json={"graph": {"schema_version": 1, "nodes": nodes, "edges": edges}, "base_revision": rev})
        await self.call("POST", f"/automations/{aid}/publish")
        if activate:
            await self.call("POST", f"/automations/{aid}/activate")
        return aid


async def mock_state() -> dict[str, Any]:
    async with httpx.AsyncClient() as c:
        return (await c.get(f"{MOCK}/state")).json()


async def tg_message(token: str, text: str = "", photo: bool = False, user_id: int = 111) -> dict[str, Any]:
    async with httpx.AsyncClient() as c:
        r = await c.post(f"{MOCK}/tg/message", json={"token": token, "chat_id": CHAT, "user_id": user_id,
                                                     "text": text, "photo": photo})
        return r.json()


async def tg_reaction(token: str, message_id: int, emoji: str) -> None:
    async with httpx.AsyncClient() as c:
        await c.post(f"{MOCK}/tg/reaction", json={"token": token, "chat_id": CHAT, "message_id": message_id, "emoji": emoji})


async def wait_sent(pred, timeout: float, after: float = 0.0) -> dict[str, Any] | None:
    end = time.time() + timeout
    while time.time() < end:
        for m in (await mock_state())["sent"]:
            if m["at"] >= after and pred(m):
                return m
        await asyncio.sleep(1)
    return None


async def wait_polled(token: str, n: int = 2, timeout: float = 60) -> None:
    """The listener polls the bot (first call -1 skips the backlog): only then send updates."""
    bot_id = token.split(":")[0]
    start = (await mock_state())["calls"].get("getUpdates", 0)
    end = time.time() + timeout
    while time.time() < end:
        if (await mock_state())["calls"].get("getUpdates", 0) >= start + n:
            return
        await asyncio.sleep(1)
    raise AssertionError(f"бот {bot_id} не опрашивается")


def google_key() -> dict[str, Any]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    return {"type": "service_account", "project_id": "stand", "private_key_id": "k1", "private_key": pem.decode(),
            "client_email": "robot@stand.iam.gserviceaccount.com", "client_id": "1",
            "token_uri": "https://oauth2.googleapis.com/token"}


async def setup_users() -> tuple[User, User, Any]:
    db = await asyncpg.connect("postgresql://af:afpass@postgres:5432/af")
    redis = Redis(host="redis", port=6379, password="redispass")
    sessions = SessionRepository(redis)
    users = []
    for tg_id, name, role in ((900001, "Пользователь А", "admin"), (900002, "Пользователь Б", "user")):
        uid = await db.fetchval(
            """INSERT INTO users (telegram_id, name, role, status) VALUES ($1, $2, $3, 'active')
               ON CONFLICT (telegram_id) DO UPDATE SET status = 'active' RETURNING id""", tg_id, name, role)
        token = secrets.token_urlsafe(32)
        await sessions.create(token, uid, 3600)
        users.append(User(name, token))
    return users[0], users[1], db


async def run(name: str, coro) -> Any:
    try:
        return await coro
    except Exception as e:  # noqa: BLE001
        report(name, False, f"{type(e).__name__}: {e}")
        traceback.print_exc()
        return None


