"""Bitrix24 REST over an incoming webhook: methods, errors in Russian, lists for the form.

The webhook address holds its secret code: requests go only to the portal of the webhook.
"""

import re
from typing import Any

from allautimize.application.blocks.base import FatalError, HttpClient, RetryableError
from allautimize.application.blocks.http.request import reply_body
from allautimize.application.blocks.http.service import json_body

__all__ = ["call", "portal_of", "whoami", "options"]

#: int: Requests a second to one portal (Bitrix24 allows about 2).
RATE = 2


def portal_of(data: dict[str, Any]) -> str:
    """Domain of the portal of the webhook."""
    found = re.match(r"^https://([^/]+)/", str(data["webhook_url"]))
    return found.group(1) if found else ""


async def call(http: HttpClient, data: dict[str, Any], method: str, params: dict[str, Any]) -> Any:
    """Call a REST method.

    Returns:
        ``result`` of the answer.

    Raises:
        FatalError: The webhook is wrong or has no rights, the data are rejected.
        RetryableError: The portal is unavailable or over its limit.
    """
    portal = portal_of(data)
    reply = await http.request(
        "POST",
        f"{data['webhook_url']}{method}.json",
        headers={"Content-Type": "application/json"},
        content=json_body(params),
        allowed_host=portal,
        rate=(f"bitrix:{portal}", RATE),
    )
    body = reply_body(reply)
    error = body.get("error") if isinstance(body, dict) else None
    if error:
        raise _error(str(error), str(body.get("error_description") or ""))
    if reply.status == 429 or reply.status >= 500:
        raise RetryableError("Bitrix24 недоступен или просит подождать")
    if reply.status >= 400 or not isinstance(body, dict):
        raise FatalError(f"Bitrix24 ответил {reply.status}")
    return body.get("result")


def _error(code: str, description: str) -> FatalError | RetryableError:
    upper = code.upper()
    if upper in ("QUERY_LIMIT_EXCEEDED", "OPERATION_TIME_LIMIT"):
        return RetryableError("Bitrix24 просит подождать")
    if upper == "INSUFFICIENT_SCOPE":
        return FatalError("У вебхука нет нужных прав: добавьте CRM, Задачи и Пользователи")
    if upper in ("NO_AUTH_FOUND", "INVALID_TOKEN", "EXPIRED_TOKEN", "INVALID_CREDENTIALS"):
        return FatalError("Bitrix24 не принял вебхук: он удалён или изменён")
    if upper in ("ERROR_NOT_FOUND", "NOT_FOUND") or "not found" in description.lower():
        return FatalError("Запись в Bitrix24 не найдена")
    if upper == "ACCESS_DENIED":
        return FatalError("У пользователя вебхука нет доступа к этой записи")
    return FatalError(f"Bitrix24: {description or code}"[:300])


async def whoami(http: HttpClient, data: dict[str, Any]) -> dict[str, Any]:
    """Portal and the user of the webhook (the check of the credential)."""
    profile = await call(http, data, "profile", {}) or {}
    name = " ".join(p for p in (profile.get("NAME"), profile.get("LAST_NAME")) if p)
    return {"portal": portal_of(data), "user": name or str(profile.get("ID", ""))}


async def options(
    http: HttpClient, data: dict[str, Any], kind: str, parent: str
) -> list[dict[str, str]]:
    """Lists for the form: pipelines of deals, stages of a pipeline, users.

    Raises:
        FatalError: Unknown list.
    """
    if kind == "bitrix24.categories":
        result = await call(http, data, "crm.category.list", {"entityTypeId": 2}) or {}
        items = result.get("categories", []) if isinstance(result, dict) else []
        found = [{"value": str(c["id"]), "label": str(c["name"])} for c in items]
        return found or [{"value": "0", "label": "Общая"}]
    if kind == "bitrix24.stages":
        category = parent.strip() or "0"
        entity = "DEAL_STAGE" if category == "0" else f"DEAL_STAGE_{category}"
        result = await call(http, data, "crm.status.list", {"filter": {"ENTITY_ID": entity}}) or []
        return [{"value": str(s["STATUS_ID"]), "label": str(s["NAME"])} for s in result]
    if kind == "bitrix24.users":
        result = await call(http, data, "user.get", {"ACTIVE": True}) or []
        return [
            {
                "value": str(u["ID"]),
                "label": " ".join(p for p in (u.get("NAME"), u.get("LAST_NAME")) if p)
                or str(u["ID"]),
            }
            for u in result
        ]
    raise FatalError(f"Неизвестный список: {kind}")
