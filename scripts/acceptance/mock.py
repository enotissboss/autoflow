"""Mock of Telegram Bot API, Google OAuth + Sheets, OpenRouter and the blockchain explorers
(Tronscan, TronGrid, Etherscan, blockchain.info) for the acceptance stand (stages 14, 22), and a
site for «Действия на сайте» (0.16.0).

HTTPS :443 for the hosts of the services (network aliases in compose, certificate of the stand
CA). HTTP :8081 — control for the scenarios: messages, reactions, transfers of wallets.
HTTP :8082 — the site ``site.stand`` (the only internal host the browser may open).
"""

import asyncio
import json
import ssl
import time
from collections import defaultdict
from typing import Any

from aiohttp import web

state: dict[str, Any] = {
    "updates": defaultdict(list),  # token -> [update]
    "events": defaultdict(asyncio.Event),
    "sent": [],  # what bots sent
    "files": defaultdict(set),  # token -> file ids the bot received
    "or_requests": [],
    "appended": [],
    "calls": defaultdict(int),
    "pixel": 0,  # hits of the internal picture of the site: the browser must not load it
}
# update_id растёт и после перезапуска мока (как в Telegram): смещение бота хранится в Redis.
counters = {"update": int(time.time()), "message": 5000, "file": 1}
SHEET = [["Товар", "Остаток"], ["Чай", "12"], ["Кофе", "5"]]

# ───────────── blockchains (stage 22) ─────────────
USDT_TRC20 = "TR7NHqjeKQxGTCi8q8ZY4pL8otSzgjLj6t"
USDT_ERC20 = "0xdAC17F958D2ee523a2206206994597C13D831ec7"
TRONSCAN_KEY = "stand-tronscan-key-0001"
ETHERSCAN_KEY = "STANDETHERSCANKEY0001"
TRON_A, TRON_B = "TDYj4uFFjCGri19QHFtoYESpxYehVX6eWa", "TXLF97ZQkLzk5g7AeTXFMzgAZ3nQnQi2Lf"
ETH_A = "0x28C6c06298d514Db089934071355E5743bf21d60"
BTC_A = "bc1qgdjqv0av3q56jvd82tkdjpy7gdp9ut8tlqmgrpmv24sq90ecnvqqjwvw97"
# Листы таблицы с кошельками: «Кошельки» (балансы, лимиты переводов), «Мультисиг».
WALLET_SHEETS = {
    "wallets": [
        ["Кошелёк", "Валюта", "Мин баланс", "Лимит", "Описание"],
        [TRON_A, "USDT", "1 000", "500", "TRON <касса>"],
        [TRON_B, "TRX", "50", "100", "TRON запас"],
        [ETH_A, "USDT", "10 000", "1 000", "Ethereum"],
        [BTC_A, "BTC", "0,5", "0,1", "Bitcoin"],
        ["", "", "", "", ""],
    ],
    "multisig": [["Кошелёк", "Описание"], [TRON_A, "Казна"], [TRON_B, "Биржа"]],
}
chain: dict[str, Any] = {
    # address -> asset -> balance (units)
    "balances": {
        TRON_A: {"USDT": "250.5", "TRX": "10"},
        TRON_B: {"USDT": "0", "TRX": "75.25"},
        ETH_A: {"USDT": "12500", "ETH": "1.5"},
        BTC_A: {"BTC": "0.25"},
    },
    "transfers": [],  # {network, address, asset, amount, incoming, counterparty, hash, ts}
    "multisig": {TRON_A: 3, TRON_B: 1},
    "blacklist": {TRON_B},
}
DECIMALS = {"USDT": 6, "USDC": 6, "TRX": 6, "ETH": 18, "BTC": 8}
JPEG = bytes.fromhex("ffd8ffe000104a46494600010100000100010000ffdb004300") + b"\x08" * 64 + b"\xff\xd9"


def ok(result: Any) -> web.Response:
    return web.json_response({"ok": True, "result": result})


def bot_user(token: str) -> dict[str, Any]:
    bot_id = int(token.split(":")[0])
    return {"id": bot_id, "is_bot": True, "first_name": f"Bot {bot_id}", "username": f"mock{bot_id}_bot"}


def chat(chat_id: Any) -> dict[str, Any]:
    cid = int(chat_id)
    return {"id": cid, "type": "supergroup" if cid < 0 else "private", "title": "Тестовая группа"}


async def form(request: web.Request) -> dict[str, Any]:
    if request.content_type == "application/json":
        return dict(await request.json())
    data = await request.post()
    out: dict[str, Any] = {}
    for key, value in data.items():
        if isinstance(value, str):
            out[key] = value
        else:  # an uploaded file: a screenshot of «Действия на сайте» is a JPEG
            out[key] = "<file:jpeg>" if value.file.read(2) == JPEG[:2] else "<file>"
    # aiogram puts the file into its own part and «attach://<part>» into the field
    for key, value in list(out.items()):
        if isinstance(value, str) and value.startswith("attach://"):
            out[key] = out.get(value.removeprefix("attach://"), value)
    return out


# ───────────── Telegram ─────────────
async def telegram(request: web.Request) -> web.Response:
    path = request.path
    if path.startswith("/file/bot"):
        return web.Response(body=JPEG, content_type="image/jpeg")
    token, _, method = path[len("/bot"):].partition("/")
    params = await form(request)
    state["calls"][method] += 1
    if method == "getMe":
        return ok(bot_user(token))
    if method == "getUpdates":
        offset = int(params.get("offset", 0) or 0)
        timeout = min(float(params.get("timeout", 0) or 0), 20)
        queue = state["updates"][token]
        if offset < 0:
            last = queue[-1:] if queue else []
            queue[:] = last
            return ok(last)
        queue[:] = [u for u in queue if u["update_id"] >= offset]
        if not queue and timeout:
            event = state["events"][token]
            event.clear()
            try:
                await asyncio.wait_for(event.wait(), timeout)
            except asyncio.TimeoutError:
                pass
            queue[:] = [u for u in state["updates"][token] if u["update_id"] >= offset]
        return ok(list(queue))
    if method in ("sendMessage", "sendPhoto"):
        counters["message"] += 1
        reply = params.get("reply_parameters")
        reply_to = json.loads(reply).get("message_id") if reply else None
        record = {
            "token_id": token.split(":")[0],
            "method": method,
            "chat_id": int(params["chat_id"]),
            "text": params.get("text", ""),
            "caption": params.get("caption", ""),
            "photo": params.get("photo"),
            "parse_mode": params.get("parse_mode"),
            "reply_to": reply_to,
            "message_id": counters["message"],
            "at": time.time(),
        }
        state["sent"].append(record)
        message: dict[str, Any] = {
            "message_id": counters["message"],
            "date": int(time.time()),
            "chat": chat(params["chat_id"]),
            "from": bot_user(token),
        }
        if method == "sendMessage":
            message["text"] = record["text"]
        else:
            message["photo"] = [{"file_id": str(params.get("photo")), "file_unique_id": "u1", "width": 1, "height": 1}]
            message["caption"] = record["caption"]
        return ok(message)
    if method == "getFile":
        file_id = params.get("file_id", "")
        if file_id not in state["files"][token]:
            return web.json_response(
                {"ok": False, "error_code": 400, "description": "Bad Request: invalid file_id"}, status=400
            )
        return ok({"file_id": file_id, "file_unique_id": "u" + file_id, "file_size": len(JPEG), "file_path": f"photos/{file_id}.jpg"})
    return ok(True)


# ───────────── blockchains ─────────────
def raw(amount: str, asset: str) -> str:
    from decimal import Decimal

    return str(int(Decimal(amount) * (Decimal(10) ** DECIMALS[asset])))


def transfers_of(network: str, address: str, asset: str, since_s: float = 0) -> list[dict[str, Any]]:
    found = [t for t in chain["transfers"] if t["network"] == network and t["address"].lower() == address.lower()
             and t["asset"] == asset and t["ts"] >= since_s]
    return sorted(found, key=lambda t: t["ts"], reverse=True)


def ends(t: dict[str, Any]) -> tuple[str, str]:
    return (t["counterparty"], t["address"]) if t["incoming"] else (t["address"], t["counterparty"])


async def tronscan(request: web.Request) -> web.Response:
    if request.headers.get("TRON-PRO-API-KEY") != TRONSCAN_KEY and not request.path.endswith(("transaction-info", "transfers", "trx")):
        return web.Response(status=401, text="401 Authorization Required")
    q, path = request.query, request.path
    if path.endswith("/account/wallet"):
        bal = chain["balances"].get(q["address"], {})
        return web.json_response({"data": [{"token_id": "_", "token_abbr": "trx", "balance": bal.get("TRX", "0")},
                                           {"token_id": USDT_TRC20, "token_abbr": "USDT", "balance": bal.get("USDT", "0")}]})
    if path.endswith("/accountv2"):
        n = chain["multisig"].get(q["address"], 1)
        return web.json_response({"ownerPermission": {"keys": [{"address": f"K{i}", "weight": 1} for i in range(n)]}})
    if path.endswith("/token_trc20/transfers"):
        items = transfers_of("tron", q["relatedAddress"], "USDT", int(q.get("start_timestamp", 0)) / 1000)
        start, limit = int(q.get("start", 0)), int(q.get("limit", 50))
        page = [{"transaction_id": t["hash"], "block_ts": int(t["ts"] * 1000), "from_address": ends(t)[0],
                 "to_address": ends(t)[1], "quant": raw(t["amount"], "USDT"), "tokenInfo": {"tokenDecimal": 6},
                 "finalResult": "SUCCESS", "contractRet": "SUCCESS", "revert": False} for t in items[start:start + limit]]
        return web.json_response({"total": len(items), "token_transfers": page})
    if path.endswith("/transfer/trx"):
        items = transfers_of("tron", q["address"], "TRX")
        start, limit = int(q.get("start", 0)), int(q.get("limit", 50))
        page = [{"hash": t["hash"], "block_timestamp": int(t["ts"] * 1000), "from": ends(t)[0], "to": ends(t)[1],
                 "amount": raw(t["amount"], "TRX"), "decimals": 6, "contract_ret": "SUCCESS", "revert": 0}
                for t in items[start:start + limit]]
        return web.json_response({"data": page})
    if path.endswith("/transaction-info"):
        t = next((x for x in chain["transfers"] if x["hash"] == q["hash"]), None)
        if t is None:
            return web.json_response({})
        frm, to = ends(t)
        return web.json_response({"hash": t["hash"], "confirmed": True, "contractRet": "SUCCESS", "timestamp": int(t["ts"] * 1000),
                                  "ownerAddress": frm, "contractType": 31, "trc20TransferInfo": [
                                      {"contract_address": USDT_TRC20, "symbol": "USDT", "from_address": frm, "to_address": to,
                                       "amount_str": raw(t["amount"], "USDT"), "decimals": 6}]})
    return web.json_response({}, status=404)


async def trongrid(request: web.Request) -> web.Response:
    body = await request.json()
    flag = "1" if body.get("owner_address") in chain["blacklist"] else "0"
    return web.json_response({"result": {"result": True}, "constant_result": [flag.rjust(64, "0")]})


async def etherscan(request: web.Request) -> web.Response:
    q = request.query
    if q.get("apikey") != ETHERSCAN_KEY:
        return web.json_response({"status": "0", "message": "NOTOK", "result": "Missing/Invalid API Key"})
    action, address = q.get("action"), q.get("address", "")
    bal = next((v for k, v in chain["balances"].items() if k.lower() == address.lower()), {})
    if action == "balance":
        return web.json_response({"status": "1", "message": "OK", "result": raw(bal.get("ETH", "0"), "ETH")})
    if action == "tokenbalance":
        return web.json_response({"status": "1", "message": "OK", "result": raw(bal.get("USDT", "0"), "USDT")})
    if action in ("tokentx", "txlist"):
        asset = "USDT" if action == "tokentx" else "ETH"
        items = transfers_of("ethereum", address, asset)
        page, offset = int(q.get("page", 1)), int(q.get("offset", 100))
        rows = [{"hash": t["hash"], "timeStamp": str(int(t["ts"])), "from": ends(t)[0], "to": ends(t)[1],
                 "value": raw(t["amount"], asset), "tokenDecimal": str(DECIMALS[asset]), "isError": "0"}
                for t in items[(page - 1) * offset: page * offset]]
        if not rows:
            return web.json_response({"status": "0", "message": "No transactions found", "result": []})
        return web.json_response({"status": "1", "message": "OK", "result": rows})
    if action == "eth_call":
        target = "0x" + q.get("data", "")[-40:]
        flag = any(a.lower() == target.lower() for a in chain["blacklist"])
        return web.json_response({"jsonrpc": "2.0", "id": 1, "result": "0x" + ("1" if flag else "0").rjust(64, "0")})
    return web.json_response({"status": "0", "message": "NOTOK", "result": f"Unknown action {action}"})


async def blockchain_info(request: web.Request) -> web.Response:
    path, q = request.path, request.query
    if path == "/balance":
        address = q["active"]
        sats = int(raw(chain["balances"].get(address, {}).get("BTC", "0"), "BTC"))
        return web.json_response({address: {"final_balance": sats, "n_tx": 1, "total_received": sats}})
    if path.startswith("/rawaddr/"):
        address = path.split("/")[2]
        items = transfers_of("bitcoin", address, "BTC")[: int(q.get("limit", 50))]
        txs = [{"hash": t["hash"], "time": int(t["ts"]), "block_height": 900000,
                "result": int(raw(t["amount"], "BTC")) * (1 if t["incoming"] else -1),
                "inputs": [{"prev_out": {"addr": ends(t)[0]}}], "out": [{"addr": ends(t)[1]}]} for t in items]
        return web.json_response({"address": address, "txs": txs})
    return web.json_response({}, status=404)


# ───────────── Google ─────────────
async def google_token(request: web.Request) -> web.Response:
    data = await request.post()
    if data.get("grant_type") != "urn:ietf:params:oauth:grant-type:jwt-bearer" or not data.get("assertion"):
        return web.json_response({"error": "invalid_grant"}, status=400)
    return web.json_response({"access_token": "mock-google-token", "expires_in": 3600, "token_type": "Bearer"})


async def sheets(request: web.Request) -> web.Response:
    if request.headers.get("Authorization") != "Bearer mock-google-token":
        return web.json_response({"error": {"code": 401, "message": "unauthorized"}}, status=401)
    parts = request.path.split("/")  # /v4/spreadsheets/<id>/values/<range>[:append]
    sheet_id, rng = parts[3], "/".join(parts[5:])
    for prefix, rows in WALLET_SHEETS.items():
        if sheet_id.startswith(prefix):
            return web.json_response({"range": rng, "majorDimension": "ROWS", "values": rows})
    if sheet_id.startswith("missing"):
        return web.json_response({"error": {"code": 404, "message": "Requested entity was not found."}}, status=404)
    if request.method == "POST" and rng.endswith(":append"):
        body = await request.json()
        state["appended"].append({"sheet": sheet_id, "range": rng[: -len(":append")], "values": body["values"]})
        row = len(SHEET) + len(state["appended"])
        return web.json_response({"updates": {"updatedRange": f"Лист1!A{row}:C{row}", "updatedRows": 1}})
    return web.json_response({"range": rng, "majorDimension": "ROWS", "values": SHEET})


# ───────────── OpenRouter ─────────────
async def openrouter(request: web.Request) -> web.Response:
    path = request.path
    auth = request.headers.get("Authorization", "")
    if path.endswith("/models"):
        return web.json_response({"data": [
            {"id": "openai/gpt-4o-mini", "name": "OpenAI: GPT-4o-mini", "pricing": {"prompt": "0.00000015", "completion": "0.0000006"},
             "architecture": {"input_modalities": ["text", "image"]}, "context_length": 128000},
            {"id": "meta-llama/llama-3.3-70b-instruct:free", "name": "Llama 3.3 70B (free)", "pricing": {"prompt": "0", "completion": "0"},
             "architecture": {"input_modalities": ["text"]}, "context_length": 131072},
        ]})
    if "bad" in auth:
        return web.json_response({"error": {"code": 401, "message": "User not found."}}, status=401)
    if path.endswith("/key"):
        return web.json_response({"data": {"label": "sk-or-v1-mock...", "usage": 1.5, "usage_daily": 0.1, "usage_weekly": 0.5,
                                           "usage_monthly": 1.2, "limit": 10, "limit_remaining": 8.5, "limit_reset": "monthly",
                                           "is_free_tier": False}})
    if path.endswith("/credits"):
        return web.json_response({"data": {"total_credits": 20, "total_usage": 1.5}})
    if path.endswith("/chat/completions"):
        body = await request.json()
        user = body["messages"][-1]["content"]
        has_image = isinstance(user, list) and any(p.get("type") == "image_url" for p in user)
        prompt = user if isinstance(user, str) else next(p["text"] for p in user if p.get("type") == "text")
        state["or_requests"].append({"model": body["model"], "has_image": has_image, "prompt": prompt,
                                     "usage": body.get("usage")})
        system = next((m["content"] for m in body["messages"] if m["role"] == "system"), "")
        if "JSON" in system:
            text = "```json\n" + json.dumps({"wallet": TRON_B, "amount": "1 234,5", "network": "TRX"}) + "\n```"
        else:
            text = "На фото: кот на подоконнике." if has_image else f"ИИ-ответ на: {prompt[:60]}"
        return web.json_response({"id": "gen-1", "model": body["model"],
                                  "choices": [{"message": {"role": "assistant", "content": text}}],
                                  "usage": {"prompt_tokens": 20, "completion_tokens": 10, "total_tokens": 30, "cost": 0.00042}})
    return web.json_response({"error": {"message": "not found"}}, status=404)


async def dispatch(request: web.Request) -> web.StreamResponse:
    host = request.host.split(":")[0]
    if host == "api.telegram.org":
        return await telegram(request)
    if host == "oauth2.googleapis.com":
        return await google_token(request)
    if host == "sheets.googleapis.com":
        return await sheets(request)
    if host == "openrouter.ai":
        return await openrouter(request)
    if host == "apilist.tronscanapi.com":
        return await tronscan(request)
    if host == "api.trongrid.io":
        return await trongrid(request)
    if host == "api.etherscan.io":
        return await etherscan(request)
    if host == "blockchain.info":
        return await blockchain_info(request)
    return web.json_response({"error": f"unknown host {host}"}, status=404)


# ───────────── control ─────────────
def push(token: str, update: dict[str, Any]) -> dict[str, Any]:
    counters["update"] += 1
    update["update_id"] = counters["update"]
    state["updates"][token].append(update)
    state["events"][token].set()
    return update


async def ctl_message(request: web.Request) -> web.Response:
    b = await request.json()
    counters["message"] += 1
    msg: dict[str, Any] = {
        "message_id": counters["message"],
        "date": int(time.time()),
        "chat": chat(b["chat_id"]),
        "from": {"id": b.get("user_id", 111), "is_bot": False, "first_name": "Тестер", "username": "tester"},
    }
    file_id = None
    if b.get("photo"):
        counters["file"] += 1
        file_id = f"PHOTO{counters['file']}"
        state["files"][b["token"]].add(file_id)
        msg["photo"] = [{"file_id": file_id, "file_unique_id": "u" + file_id, "width": 800, "height": 600}]
        if b.get("text"):
            msg["caption"] = b["text"]
    else:
        msg["text"] = b.get("text", "")
    if b.get("reply_to"):
        msg["reply_to_message"] = {"message_id": b["reply_to"], "date": int(time.time()), "chat": chat(b["chat_id"])}
    update = push(b["token"], {"message": msg})
    return web.json_response({"update_id": update["update_id"], "message_id": msg["message_id"], "file_id": file_id})


async def ctl_reaction(request: web.Request) -> web.Response:
    b = await request.json()
    update = push(b["token"], {"message_reaction": {
        "chat": chat(b["chat_id"]), "message_id": b["message_id"],
        "user": {"id": b.get("user_id", 111), "is_bot": False, "first_name": "Тестер"},
        "date": int(time.time()), "old_reaction": [], "new_reaction": [{"type": "emoji", "emoji": b["emoji"]}],
    }})
    return web.json_response({"update_id": update["update_id"]})


async def ctl_transfer(request: web.Request) -> web.Response:
    """A transfer of a wallet: {network, address, asset, amount, incoming, counterparty, ago_s}."""
    b = await request.json()
    counters["file"] += 1
    prefix = "0x" if b["network"] == "ethereum" else ""
    tx = {**b, "hash": prefix + f"{counters['file']:064x}", "ts": time.time() - float(b.get("ago_s", 0))}
    chain["transfers"].append(tx)
    return web.json_response(tx)


# ───────────── site for the browser (0.16.0) ─────────────
SITE = """<!doctype html><html><head><title>Стенд</title></head><body>
<h1>Мок-сайт</h1>
<button onclick="setTimeout(() => document.getElementById('s').textContent = 'Секрет 42', 1000)">
Показать</button>
<p id="s"></p>
<label>Имя <input id="name"></label>
<input placeholder="Город" id="city">
<button onclick="document.getElementById('r').textContent =
  'Привет, ' + document.getElementById('name').value">Отправить</button>
<p id="r"></p>
<img src="http://mock:8081/pixel" alt="">
</body></html>"""


async def site(request: web.Request) -> web.Response:
    return web.Response(text=SITE, content_type="text/html")


async def ctl_pixel(request: web.Request) -> web.Response:
    state["pixel"] += 1
    return web.Response(body=JPEG, content_type="image/jpeg")


async def ctl_state(request: web.Request) -> web.Response:
    return web.json_response({
        "sent": state["sent"], "or_requests": state["or_requests"], "appended": state["appended"],
        "pixel": state["pixel"],
        "calls": dict(state["calls"]), "pending": {k: len(v) for k, v in state["updates"].items()},
    })


async def ctl_reset(request: web.Request) -> web.Response:
    state["sent"].clear(); state["or_requests"].clear(); state["appended"].clear()
    return web.json_response({"ok": True})


async def main() -> None:
    tls = web.Application(client_max_size=30 * 1024 * 1024)
    tls.router.add_route("*", "/{tail:.*}", dispatch)
    ctl = web.Application()
    ctl.router.add_post("/tg/message", ctl_message)
    ctl.router.add_post("/tg/reaction", ctl_reaction)
    ctl.router.add_get("/state", ctl_state)
    ctl.router.add_post("/chain/transfer", ctl_transfer)
    ctl.router.add_post("/reset", ctl_reset)
    ctl.router.add_get("/pixel", ctl_pixel)
    web_site = web.Application()
    web_site.router.add_get("/", site)
    ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    ctx.load_cert_chain("/stand/certs/mock.crt", "/stand/certs/mock.key")
    r1, r2, r3 = web.AppRunner(tls), web.AppRunner(ctl), web.AppRunner(web_site)
    await r1.setup(); await r2.setup(); await r3.setup()
    await web.TCPSite(r1, "0.0.0.0", 443, ssl_context=ctx).start()
    await web.TCPSite(r2, "0.0.0.0", 8081).start()
    await web.TCPSite(r3, "0.0.0.0", 8082).start()
    print("mock ready", flush=True)
    await asyncio.Event().wait()


asyncio.run(main())
