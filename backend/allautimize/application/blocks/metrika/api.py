"""Yandex Metrica Management API: offline conversions of a counter."""

from typing import Any

from allautimize.application.blocks.base import FatalError, HttpClient, RetryableError
from allautimize.application.blocks.http.request import reply_body

__all__ = ["call", "whoami", "options", "HOST"]

HOST = "api-metrika.yandex.net"
BASE = f"https://{HOST}/management/v1"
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
    answer = reply_body(reply)
    if 200 <= reply.status < 300:
        return answer
    if reply.status == 429 or reply.status >= 500:
        raise RetryableError("Метрика недоступна или просит подождать")
    if reply.status == 401:
        raise FatalError("Метрика не приняла токен: он отозван или истёк")
    if reply.status == 403:
        raise FatalError("У токена нет доступа к счётчику: нужен доступ на изменение")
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
