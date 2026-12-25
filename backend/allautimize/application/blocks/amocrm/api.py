"""amoCRM API v4 with a long-lived token of a private integration."""

from typing import Any
from urllib.parse import urlparse

from allautimize.application.blocks.base import FatalError, HttpClient, RetryableError
from allautimize.application.blocks.http.request import reply_body
from allautimize.application.blocks.http.service import json_body

__all__ = ["call", "host_of", "whoami", "options"]

#: int: Requests a second to one account (amoCRM allows 7).
RATE = 7


def host_of(data: dict[str, Any]) -> str:
    """Domain of the account."""
    return urlparse(str(data["account"])).hostname or ""


async def call(
    http: HttpClient,
    data: dict[str, Any],
    method: str,
    path: str,
    body: Any = None,
    params: list[tuple[str, str]] | None = None,
) -> Any:
    """Call the API.

    Returns:
        JSON of the answer; ``None`` for «nothing found» (204).

    Raises:
        FatalError: The token is rejected, the account is not paid, the data are wrong.
        RetryableError: amoCRM is unavailable or asks to wait.
    """
    host = host_of(data)
    reply = await http.request(
        method,
        f"{data['account']}/api/v4{path}",
        params=params,
        headers={"Authorization": f"Bearer {data['token']}", "Content-Type": "application/json"},
        content=json_body(body) if body is not None else None,
        allowed_host=host,
        rate=(f"amo:{host}", RATE),
    )
    if reply.status == 204:
        return None
    answer = reply_body(reply)
    if 200 <= reply.status < 300:
        return answer
    if reply.status == 429 or reply.status >= 500:
        raise RetryableError("amoCRM недоступен или просит подождать")
    if reply.status == 401:
        raise FatalError("amoCRM не принял токен: он отозван или истёк — создайте новый")
    if reply.status == 402:
        raise FatalError("Аккаунт amoCRM не оплачен")
    if reply.status == 403:
        raise FatalError("У токена amoCRM нет прав на это действие")
    detail = ""
    if isinstance(answer, dict):
        errors = (answer.get("validation-errors") or [{}])[0].get("errors") or []
        detail = "; ".join(str(e.get("detail") or e.get("code")) for e in errors[:3])
        detail = detail or str(answer.get("detail") or answer.get("title") or "")
    raise FatalError(f"amoCRM: {detail or reply.status}"[:300])


async def whoami(http: HttpClient, data: dict[str, Any]) -> dict[str, Any]:
    """Name of the account (the check of the credential)."""
    account = await call(http, data, "GET", "/account") or {}
    return {"name": str(account.get("name") or ""), "account": host_of(data)}


async def options(
    http: HttpClient, data: dict[str, Any], kind: str, parent: str
) -> list[dict[str, str]]:
    """Lists for the form: pipelines, stages of a pipeline, users.

    Raises:
        FatalError: Unknown list.
    """
    if kind == "amocrm.pipelines":
        found = await call(http, data, "GET", "/leads/pipelines") or {}
        return [
            {"value": str(p["id"]), "label": str(p["name"])}
            for p in (found.get("_embedded") or {}).get("pipelines", [])
        ]
    if kind == "amocrm.statuses":
        if not parent.strip():
            return []
        found = await call(http, data, "GET", f"/leads/pipelines/{int(parent)}") or {}
        return [
            {"value": str(s["id"]), "label": str(s["name"])}
            for s in (found.get("_embedded") or {}).get("statuses", [])
        ]
    if kind == "amocrm.users":
        found = await call(http, data, "GET", "/users") or {}
        return [
            {"value": str(u["id"]), "label": str(u["name"])}
            for u in (found.get("_embedded") or {}).get("users", [])
        ]
    raise FatalError(f"Неизвестный список: {kind}")
