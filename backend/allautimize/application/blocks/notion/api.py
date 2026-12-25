"""Notion API of an internal integration: databases, pages, values by the type of a column."""

import hashlib
import re
from typing import Any

from allautimize.application.blocks.base import FatalError, HttpClient, RetryableError
from allautimize.application.blocks.http.request import reply_body
from allautimize.application.blocks.http.service import json_body, plain, to_number

__all__ = [
    "call",
    "notion_id",
    "database",
    "to_property",
    "from_property",
    "row_of",
    "whoami",
    "options",
]

BASE = "https://api.notion.com/v1"
HOST = "api.notion.com"
VERSION = "2022-06-28"
#: int: Requests a second (Notion allows about 3 per integration).
RATE = 3
#: int: Longest text of one rich text piece.
MAX_TEXT = 2000
#: re.Pattern: 32 hex digits of an id, with or without dashes, inside a link too.
_ID = re.compile(r"([0-9a-f]{8}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{4}-?[0-9a-f]{12})", re.I)


def notion_id(value: str, field: str) -> str:
    """Id of a database or a page from its link or the id.

    Raises:
        FatalError: No id in the value.
    """
    found = _ID.findall(str(value).split("?")[0])
    if not found:
        raise FatalError(f"«{field}»: вставьте ссылку на страницу или базу Notion")
    return found[-1].replace("-", "")


async def call(
    http: HttpClient, data: dict[str, Any], method: str, path: str, body: Any = None
) -> Any:
    """Call the API.

    Raises:
        FatalError: The token is rejected, no access, the data are wrong.
        RetryableError: Notion is unavailable or asks to wait.
    """
    token = str(data["token"])
    reply = await http.request(
        method,
        f"{BASE}{path}",
        headers={
            "Authorization": f"Bearer {token}",
            "Notion-Version": VERSION,
            "Content-Type": "application/json",
        },
        content=json_body(body) if body is not None else None,
        allowed_host=HOST,
        rate=(f"notion:{hashlib.sha256(token.encode()).hexdigest()[:16]}", RATE),
    )
    answer = reply_body(reply)
    if 200 <= reply.status < 300:
        return answer
    message = str(answer.get("message", "")) if isinstance(answer, dict) else ""
    if reply.status == 429 or reply.status >= 500:
        raise RetryableError("Notion недоступен или просит подождать")
    if reply.status == 401:
        raise FatalError("Notion не принял токен: интеграция удалена или токен изменён")
    if reply.status == 404 or reply.status == 403:
        raise FatalError(
            "Нет доступа: откройте страницу или базу → «…» → Connections → добавьте интеграцию"
        )
    raise FatalError(f"Notion: {message or reply.status}"[:300])


async def database(http: HttpClient, data: dict[str, Any], database_id: str) -> dict[str, Any]:
    """Columns of a database: name → its schema (``type``…)."""
    found = await call(http, data, "GET", f"/databases/{database_id}") or {}
    properties: dict[str, Any] = found.get("properties", {})
    return properties


def _rich(text: str) -> list[dict[str, Any]]:
    return [
        {"type": "text", "text": {"content": text[i : i + MAX_TEXT]}}
        for i in range(0, max(len(text), 1), MAX_TEXT)
    ][:100]


def to_property(name: str, schema: dict[str, Any], value: Any) -> dict[str, Any]:
    """Value of a column in the form Notion wants it.

    Raises:
        FatalError: A column of a type that cannot be written (people, files, relations).
    """
    kind = schema.get("type")
    text = plain(value).strip()
    if kind == "title":
        return {"title": _rich(text)}
    if kind == "rich_text":
        return {"rich_text": _rich(text)}
    if kind == "number":
        return {"number": to_number(value, name)}
    if kind in ("select", "status"):
        return {kind: {"name": text[:100]} if text else None}
    if kind == "multi_select":
        return {"multi_select": [{"name": t.strip()[:100]} for t in text.split(",") if t.strip()]}
    if kind == "date":
        return {"date": {"start": text} if text else None}
    if kind == "checkbox":
        return {"checkbox": text.casefold() in ("true", "1", "да", "yes", "on")}
    if kind in ("email", "phone_number", "url"):
        return {kind: text or None}
    raise FatalError(f"Колонку «{name}» ({kind}) записать нельзя")


def from_property(schema: dict[str, Any]) -> Any:
    """Plain value of a column of a page."""
    kind = schema.get("type")
    value = schema.get(kind) if kind else None
    if kind in ("title", "rich_text"):
        return "".join(str(p.get("plain_text", "")) for p in value or [])
    if kind in ("select", "status"):
        return (value or {}).get("name", "")
    if kind == "multi_select":
        return ", ".join(str(v.get("name", "")) for v in value or [])
    if kind == "date":
        return (value or {}).get("start", "")
    if kind == "formula":
        inner = value or {}
        return inner.get(inner.get("type", ""), "")
    if kind in ("number", "checkbox", "email", "phone_number", "url", "created_time"):
        return value
    if kind == "unique_id":
        inner = value or {}
        return f"{inner.get('prefix') or ''}{inner.get('number', '')}"
    return ""


def row_of(page: dict[str, Any]) -> dict[str, Any]:
    """A page of a database as a row: id, link and the values of its columns."""
    return {
        "id": str(page.get("id", "")),
        "url": str(page.get("url", "")),
        "fields": {name: from_property(p) for name, p in (page.get("properties") or {}).items()},
    }


async def whoami(http: HttpClient, data: dict[str, Any]) -> dict[str, Any]:
    """Name of the integration and its workspace (the check of the credential)."""
    me = await call(http, data, "GET", "/users/me") or {}
    bot = me.get("bot") or {}
    return {"name": str(me.get("name") or ""), "workspace": str(bot.get("workspace_name") or "")}


async def options(
    http: HttpClient, data: dict[str, Any], kind: str, parent: str
) -> list[dict[str, str]]:
    """Lists for the form: databases the integration sees, columns of a database.

    Raises:
        FatalError: Unknown list.
    """
    if kind == "notion.databases":
        found = await call(
            http,
            data,
            "POST",
            "/search",
            {"filter": {"property": "object", "value": "database"}, "page_size": 100},
        )
        return [
            {
                "value": str(d["id"]).replace("-", ""),
                "label": "".join(t.get("plain_text", "") for t in d.get("title", []))
                or "Без названия",
            }
            for d in (found or {}).get("results", [])
        ]
    if kind == "notion.columns":
        if not parent.strip():
            return []
        columns = await database(http, data, notion_id(parent, "База"))
        return [
            {"value": name, "label": f"{name} ({p.get('type')})"} for name, p in columns.items()
        ]
    raise FatalError(f"Неизвестный список: {kind}")
