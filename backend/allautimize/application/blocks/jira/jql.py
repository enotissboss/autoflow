"""JQL from the filters of «Jira: найти карточки» v2 (the builder of the form).

Every value goes in quotes with ``\\`` and ``"`` escaped: a text from an earlier block cannot
close the quotes and add conditions of its own. Field ids are checked by a pattern. The site
shows the same query (``frontend/src/features/block-settings/jql.ts``); both follow the cases
of ``frontend/docs/jql-cases.json``.
"""

import re
from collections.abc import Mapping, Sequence
from typing import Any

__all__ = [
    "build_jql",
    "quote",
    "CONDITION_OPERATORS",
    "ORDERS",
    "PERIODS",
    "UNITS",
    "ASSIGNEES",
    "FIELD_ID",
    "PROJECT_KEY",
]

#: dict[str, str]: Period of a date field → title.
PERIODS = {
    "any": "Любое время",
    "today": "Сегодня",
    "yesterday": "Вчера",
    "last": "За последние…",
    "week": "На этой неделе",
    "month": "В этом месяце",
    "range": "С даты по дату",
}
#: dict[str, str]: Unit of «за последние N» → title.
UNITS = {"h": "часов", "d": "дней"}
#: dict[str, str]: Who the assignee is → title.
ASSIGNEES = {
    "any": "Любой",
    "me": "Я (владелец подключения)",
    "none": "Не назначен",
    "login": "Логин или accountId…",
}
#: dict[str, str]: Operator of an own condition → title.
CONDITION_OPERATORS = {
    "eq": "равно",
    "ne": "не равно",
    "in": "одно из (через запятую)",
    "contains": "содержит",
    "empty": "пусто",
    "not_empty": "не пусто",
    "gt": "больше",
    "lt": "меньше",
}
#: dict[str, str]: ORDER BY → title.
ORDERS = {
    "created DESC": "Сначала новые",
    "created ASC": "Сначала старые",
    "updated DESC": "Недавно изменённые",
    "priority DESC": "Сначала важные",
    "duedate ASC": "По сроку",
}
#: re.Pattern: Id of a field: ``customfield_10105``, ``duedate``.
FIELD_ID = re.compile(r"^[A-Za-z][A-Za-z0-9_.]{0,59}$")
#: re.Pattern: Key of a project: ``PSD``.
PROJECT_KEY = re.compile(r"^[A-Z][A-Z0-9_]{0,49}$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_CUSTOM = re.compile(r"^customfield_(\d+)$")


def quote(value: str) -> str:
    """A JQL string: ``"…"`` with ``\\`` and ``"`` escaped."""
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def _one_of(field: str, values: Sequence[str]) -> str:
    clean = [v.strip() for v in values if v.strip()]
    if not clean:
        return ""
    if len(clean) == 1:
        return f"{field} = {quote(clean[0])}"
    return f"{field} in ({', '.join(quote(v) for v in clean)})"


def _field(name: str) -> str:
    """A field of a condition: ``customfield_10105`` → ``cf[10105]`` (JQL knows it so)."""
    found = _CUSTOM.match(name)
    return f"cf[{found.group(1)}]" if found else name


#: dict[str, str]: Periods without numbers: ``{f}`` is the field.
_FIXED_PERIODS = {
    "today": "{f} >= startOfDay()",
    "yesterday": "{f} >= startOfDay(-1) AND {f} < startOfDay()",
    "week": "{f} >= startOfWeek()",
    "month": "{f} >= startOfMonth()",
}


def _period(field: str, s: Mapping[str, Any], prefix: str) -> str:
    kind = s.get(prefix, "any")
    if kind in _FIXED_PERIODS:
        return _FIXED_PERIODS[kind].format(f=field)
    if kind == "last":
        unit = s.get(f"{prefix}_unit") if s.get(f"{prefix}_unit") in UNITS else "d"
        return f"{field} >= -{max(1, int(s.get(f'{prefix}_n') or 1))}{unit}"
    if kind == "range":
        return _range(field, s.get(f"{prefix}_from"), s.get(f"{prefix}_to"))
    return ""


def _range(field: str, start: Any, end: Any) -> str:
    start, end = str(start or "").strip(), str(end or "").strip()
    for value in (start, end):
        if value and not _DATE.match(value):
            raise ValueError(f"Дата «{value[:20]}» — не в виде ГГГГ-ММ-ДД")
    parts = [f"{field} >= {quote(start)}" if start else ""]
    parts.append(f"{field} <= {quote(end + ' 23:59')}" if end else "")
    return " AND ".join(p for p in parts if p)


def _condition(item: Mapping[str, Any]) -> str:
    name = str(item.get("field") or "").strip()
    if not name:
        return ""
    if not FIELD_ID.match(name):
        raise ValueError(f"«{name[:40]}» — не id поля (customfield_10105, duedate…)")
    field = _field(name)
    operator = item.get("operator", "eq")
    value = str(item.get("value") or "")
    if operator == "empty":
        return f"{field} is EMPTY"
    if operator == "not_empty":
        return f"{field} is not EMPTY"
    if operator == "in":
        return _one_of(field, value.split(","))
    signs = {"eq": "=", "ne": "!=", "contains": "~", "gt": ">", "lt": "<"}
    if operator not in signs:
        raise ValueError(f"Неизвестное условие «{operator}»")
    return f"{field} {signs[operator]} {quote(value)}"


def build_jql(s: Mapping[str, Any]) -> str:
    """The query of the builder: filters joined by AND, then ORDER BY.

    Args:
        s: Settings of the block (after templates).

    Raises:
        ValueError: A wrong field id, a date or an operator; the text is for the user.
    """
    project = str(s.get("project") or "").strip()
    parts = [f"project = {quote(project)}" if project else ""]
    parts.append(_one_of("status", s.get("statuses") or []))
    parts.append(_period("created", s, "created"))
    parts.append(_one_of("issuetype", s.get("issue_types") or []))
    assignee = s.get("assignee", "any")
    if assignee == "me":
        parts.append("assignee = currentUser()")
    elif assignee == "none":
        parts.append("assignee is EMPTY")
    elif assignee == "login":
        parts.append(_one_of("assignee", [str(s.get("assignee_login") or "")]))
    parts.append(_one_of("labels", s.get("labels") or []))
    parts.append(_one_of("priority", s.get("priorities") or []))
    parts.append(_period("updated", s, "updated"))
    text = str(s.get("text") or "").strip()
    if text:
        parts.append(f"text ~ {quote(text)}")
    parts.extend(_condition(item) for item in s.get("conditions") or [])
    where = " AND ".join(p for p in parts if p)
    order = s.get("order") if s.get("order") in ORDERS else "created DESC"
    return f"{where} ORDER BY {order}" if where else f"ORDER BY {order}"
