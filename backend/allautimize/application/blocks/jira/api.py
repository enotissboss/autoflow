"""Jira REST API: Data Center / Server (Personal Access Token) and Cloud (email + API token).

Data Center searches with ``/rest/api/2/search`` (``startAt``), Cloud with
``/rest/api/3/search/jql`` (``nextPageToken``); issues, comments and attachments are read with
``/rest/api/2`` on both. Texts come as wiki markup (v2) or as ADF trees (v3): both become plain
text. The token goes only to the host of the credential.
"""

import base64
import hashlib
import json
import re
from typing import Any
from urllib.parse import urlparse

from allautimize.application.blocks.base import FatalError, HttpClient, RetryableError
from allautimize.application.blocks.http.request import reply_body
from allautimize.application.blocks.http.service import json_body

__all__ = [
    "call",
    "download",
    "options",
    "search",
    "issue_row",
    "text_of",
    "whoami",
    "base_url",
    "BASE_FIELDS",
    "MAX_ISSUES",
]

#: int: Requests a second per token.
RATE = 5
#: int: Most issues of one search.
MAX_ISSUES = 500
#: int: Issues in one page of a search.
PAGE = 100
#: int: Longest text of a description or a comment in the output.
MAX_TEXT = 20_000
#: list[str]: Fields every issue of a search has in the output.
BASE_FIELDS = [
    "summary",
    "status",
    "issuetype",
    "priority",
    "assignee",
    "reporter",
    "created",
    "updated",
    "labels",
    "description",
    "attachment",
]


def base_url(data: dict[str, Any]) -> str:
    """Address of the Jira of a credential, without the last slash."""
    return str(data["url"]).rstrip("/")


def _host(data: dict[str, Any]) -> str:
    return urlparse(base_url(data)).hostname or ""


def _auth(data: dict[str, Any]) -> str:
    """Authorization: Cloud — Basic of email and API token, Data Center — Bearer of the PAT."""
    token = str(data["token"])
    email = str(data.get("email") or "").strip()
    if email:
        return "Basic " + base64.b64encode(f"{email}:{token}".encode()).decode()
    return f"Bearer {token}"


def _rate(data: dict[str, Any]) -> tuple[str, int]:
    return f"jira:{hashlib.sha256(str(data['token']).encode()).hexdigest()[:16]}", RATE


def _errors(answer: Any) -> str:
    """Messages of Jira: ``errorMessages`` and ``errors`` of the answer."""
    if not isinstance(answer, dict):
        return ""
    found = [str(m) for m in answer.get("errorMessages") or []]
    found += [f"{k}: {v}" for k, v in (answer.get("errors") or {}).items()]
    return "; ".join(found)


async def call(
    http: HttpClient,
    data: dict[str, Any],
    method: str,
    path: str,
    params: list[tuple[str, str]] | None = None,
    body: Any = None,
) -> Any:
    """Call the API of the Jira of the credential.

    Raises:
        FatalError: The token is rejected, no access, not found, a wrong JQL.
        RetryableError: Jira is unavailable or asks to wait.
    """
    headers = {"Authorization": _auth(data), "Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    reply = await http.request(
        method,
        f"{base_url(data)}{path}",
        params=params,
        headers=headers,
        content=json_body(body) if body is not None else None,
        timeout=30.0,
        allowed_host=_host(data),
        rate=_rate(data),
    )
    answer = reply_body(reply)
    if 200 <= reply.status < 300:
        return answer
    detail = _errors(answer)
    if reply.status == 429 or reply.status >= 500:
        raise RetryableError("Jira недоступна или просит подождать")
    if reply.status == 401:
        raise FatalError("Jira не приняла токен: проверьте подключение")
    if reply.status == 403:
        raise FatalError("Нет доступа в Jira: у владельца токена нет прав на это")
    if reply.status == 404:
        raise FatalError(f"Jira: не найдено{': ' + detail if detail else ''}"[:300])
    raise FatalError(f"Jira: {detail or reply.status}"[:300])


async def download(http: HttpClient, data: dict[str, Any], url: str) -> bytes:
    """An attachment of the Jira of the credential (its ``content`` link).

    Raises:
        FatalError: A link of another site, the file is too big or not found.
        RetryableError: Jira is unavailable.
    """
    if urlparse(url).hostname != _host(data):
        raise FatalError("Ссылка не на вложение этой Jira")
    reply = await http.request(
        "GET",
        url,
        headers={"Authorization": _auth(data)},
        timeout=60.0,
        allowed_host=_host(data),
        rate=_rate(data),
    )
    if reply.status == 429 or reply.status >= 500:
        raise RetryableError("Jira недоступна или просит подождать")
    if reply.status in (401, 403):
        raise FatalError("Jira не дала скачать вложение: нет доступа")
    if not 200 <= reply.status < 300:
        raise FatalError(f"Вложение не скачано: Jira ответила {reply.status}")
    if reply.truncated:
        raise FatalError("Вложение слишком большое (больше 2 МБ)")
    return reply.content


async def search(
    http: HttpClient, data: dict[str, Any], jql: str, fields: list[str], limit: int
) -> list[dict[str, Any]]:
    """Issues of a JQL, at most ``limit``.

    Raises:
        FatalError: A wrong JQL, no access.
        RetryableError: Jira is unavailable.
    """
    issues: list[dict[str, Any]] = []
    cloud = bool(str(data.get("email") or "").strip())
    token: str | None = None
    while len(issues) < limit:
        size = min(PAGE, limit - len(issues))
        if cloud:
            body: dict[str, Any] = {"jql": jql, "fields": fields, "maxResults": size}
            if token:
                body["nextPageToken"] = token
            page = await call(http, data, "POST", "/rest/api/3/search/jql", body=body) or {}
        else:
            body = {"jql": jql, "fields": fields, "startAt": len(issues), "maxResults": size}
            page = await call(http, data, "POST", "/rest/api/2/search", body=body) or {}
        batch = [i for i in page.get("issues") or [] if isinstance(i, dict)]
        issues.extend(batch)
        if not batch:
            break
        if cloud:
            token = page.get("nextPageToken")
            if page.get("isLast", not token) or not token:
                break
        elif len(issues) >= int(page.get("total") or 0):
            break
    return issues[:limit]


def text_of(value: Any) -> str:
    """Plain text of a description or a comment: wiki markup (v2) as it is, ADF (v3) — its text."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value

    def walk(node: Any) -> str:
        if isinstance(node, list):
            return "".join(walk(item) for item in node)
        if not isinstance(node, dict):
            return ""
        kind = node.get("type")
        if kind == "text":
            return str(node.get("text", ""))
        if kind == "mention":
            return str((node.get("attrs") or {}).get("text", ""))
        if kind == "hardBreak":
            return "\n"
        inner = walk(node.get("content") or [])
        return inner + "\n" if kind in ("paragraph", "heading", "listItem") else inner

    return walk(value).strip()


def plain(value: Any) -> Any:
    """Value of a field for the next blocks: a name of an option, a person, a list of them."""
    if isinstance(value, dict):
        for key in ("value", "name", "displayName", "key"):
            if key in value:
                return value[key]
        if value.get("type") == "doc":
            return text_of(value)
        return json.dumps(value, ensure_ascii=False)[:1000]
    if isinstance(value, list):
        return [plain(item) for item in value]
    return value


def attachment_row(item: dict[str, Any]) -> dict[str, Any]:
    """An attachment as the blocks give it."""
    mime = str(item.get("mimeType", ""))
    return {
        "id": str(item.get("id", "")),
        "filename": str(item.get("filename", "")),
        "mime": mime,
        "size": int(item.get("size") or 0),
        "url": str(item.get("content", "")),
        "is_image": mime.startswith("image/"),
        "created": str(item.get("created", "")),
    }


def issue_row(issue: dict[str, Any], base: str, extra: list[str]) -> dict[str, Any]:
    """An issue as the blocks give it: the common fields, attachments and the extra fields."""
    fields: dict[str, Any] = issue.get("fields") or {}
    attachments = [attachment_row(a) for a in fields.get("attachment") or [] if isinstance(a, dict)]
    key = str(issue.get("key", ""))
    return {
        "key": key,
        "url": f"{base}/browse/{key}",
        "summary": str(fields.get("summary") or ""),
        "status": plain(fields.get("status")) or "",
        "type": plain(fields.get("issuetype")) or "",
        "priority": plain(fields.get("priority")) or "",
        "assignee": plain(fields.get("assignee")) or "",
        "reporter": plain(fields.get("reporter")) or "",
        "created": str(fields.get("created") or ""),
        "updated": str(fields.get("updated") or ""),
        "labels": [str(label) for label in fields.get("labels") or []],
        "description": text_of(fields.get("description"))[:MAX_TEXT],
        "attachments": attachments,
        "images_count": sum(1 for a in attachments if a["is_image"]),
        "fields": {name: plain(fields.get(name)) for name in extra},
    }


async def whoami(http: HttpClient, data: dict[str, Any]) -> dict[str, Any]:
    """Name of the owner of the token (the check of the credential)."""
    me = await call(http, data, "GET", "/rest/api/2/myself") or {}
    return {"name": str(me.get("displayName") or me.get("name") or ""), "url": base_url(data)}


#: re.Pattern: Key of a project (the parent of a list): only it goes into a path.
_PROJECT = re.compile(r"^[A-Z][A-Z0-9_]{0,49}$")


async def options(
    http: HttpClient, data: dict[str, Any], kind: str, parent: str
) -> list[dict[str, str]]:
    """Lists for the builder of «Найти карточки»: projects, statuses, issue types, priorities.

    Statuses and types are those of the project ``parent`` (a key), or all of the Jira.

    Raises:
        FatalError: Unknown list, no access.
        RetryableError: Jira is unavailable.
    """
    project = parent.strip() if _PROJECT.match(parent.strip()) else ""
    if kind == "jira.projects":
        found = await call(http, data, "GET", "/rest/api/2/project") or []
        return [
            {"value": str(p["key"]), "label": f"{p['key']} — {p.get('name') or p['key']}"}
            for p in found
            if isinstance(p, dict) and p.get("key")
        ]
    if kind == "jira.statuses":
        if project:
            by_type = await call(http, data, "GET", f"/rest/api/2/project/{project}/statuses")
            statuses = [s for t in by_type or [] for s in (t.get("statuses") or [])]
        else:
            statuses = await call(http, data, "GET", "/rest/api/2/status") or []
        return _names(statuses)
    if kind == "jira.issuetypes":
        if project:
            info = await call(http, data, "GET", f"/rest/api/2/project/{project}") or {}
            types = info.get("issueTypes") or []
        else:
            types = await call(http, data, "GET", "/rest/api/2/issuetype") or []
        return _names(types)
    if kind == "jira.priorities":
        return _names(await call(http, data, "GET", "/rest/api/2/priority") or [])
    raise FatalError(f"Неизвестный список: {kind}")


def _names(items: Any) -> list[dict[str, str]]:
    """Unique names of Jira objects (statuses repeat across issue types) as options."""
    names = [str(i["name"]) for i in items if isinstance(i, dict) and i.get("name")]
    return [{"value": n, "label": n} for n in dict.fromkeys(names)]
