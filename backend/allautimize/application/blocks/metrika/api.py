"""Yandex Metrica: Management API (offline conversions) and Reporting API (``stat``, этап 10)."""

from typing import Any

from allautimize.application.blocks.base import FatalError, HttpClient, HttpReply, RetryableError
from allautimize.application.blocks.http.request import reply_body

__all__ = ["call", "stat", "whoami", "options", "HOST"]

HOST = "api-metrika.yandex.net"
BASE = f"https://{HOST}/management/v1"
#: str: Reporting API (tables of visits, sources…).
STAT = f"https://{HOST}/stat/v1/data"
#: int: Requests a second (Metrica allows up to 30 per user).
RATE = 5


async def call(
    http: HttpClient,
    data: dict[str, Any],
    method: str,
    path: str,
    *,
    params: list[tuple[str, str]] | None = None,
    content: bytes | None = None,
    content_type: str | None = None,
) -> Any:
    """Call the API.

    Raises:
        FatalError: The token is rejected, no access to the counter, wrong data.
        RetryableError: Metrica is unavailable or asks to wait.
    """
    headers = {"Authorization": f"OAuth {data['token']}"}
    if content_type:
        headers["Content-Type"] = content_type
    reply = await http.request(
        method,
        f"{BASE}{path}",
        params=params,
        headers=headers,
        content=content,
        allowed_host=HOST,
        rate=(f"metrika:{data['counter_id']}", RATE),
    )
    return _answer(reply)


async def stat(
    http: HttpClient, data: dict[str, Any], counter_id: int, params: list[tuple[str, str]]
) -> Any:
    """A table of the Reporting API for one counter (TZ-aurora, этап 10).

    Raises:
        FatalError: The token is rejected, no access to the counter, wrong metrics.
        RetryableError: Metrica is unavailable or asks to wait.
    """
    reply = await http.request(
        "GET",
        STAT,
        params=[("ids", str(counter_id)), *params],
        headers={"Authorization": f"OAuth {data['token']}"},
        allowed_host=HOST,
        rate=(f"metrika:{counter_id}", RATE),
    )
    return _answer(reply)


def _answer(reply: HttpReply) -> Any:
    """Body of a successful reply.

    Raises:
        FatalError: The token is rejected, no access, wrong data.
        RetryableError: Metrica is unavailable or asks to wait.
    """
    answer = reply_body(reply)
    if 200 <= reply.status < 300:
        return answer
    if reply.status == 429 or reply.status >= 500:
        raise RetryableError("Метрика недоступна или просит подождать")
    if reply.status == 401:
        raise FatalError("Метрика не приняла токен: он отозван или истёк")
    if reply.status == 403:
        raise FatalError("У токена нет доступа к счётчику (для конверсий — доступ на изменение)")
    message = str(answer.get("message", "")) if isinstance(answer, dict) else ""
    raise FatalError(f"Метрика: {message or reply.status}"[:300])


async def whoami(http: HttpClient, data: dict[str, Any]) -> dict[str, Any]:
    """Name and site of the counter (the check of the credential)."""
    found = await call(http, data, "GET", f"/counter/{int(data['counter_id'])}") or {}
    counter = found.get("counter") or {}
    return {"name": str(counter.get("name") or ""), "site": str(counter.get("site") or "")}


async def options(
    http: HttpClient, data: dict[str, Any], kind: str, parent: str
) -> list[dict[str, str]]:
    """Goals of the counter with an identifier (JavaScript events): the target of a conversion.

    Raises:
        FatalError: Unknown list.
    """
    if kind != "metrika.goals":
        raise FatalError(f"Неизвестный список: {kind}")
    found = await call(http, data, "GET", f"/counter/{int(data['counter_id'])}/goals") or {}
    out = []
    for goal in found.get("goals", []):
        conditions = goal.get("conditions") or []
        identifier = str(conditions[0].get("url", "")) if conditions else ""
        if goal.get("type") == "action" and identifier:
            out.append(
                {"value": identifier, "label": f"{goal.get('name', identifier)} ({identifier})"}
            )
    return out
