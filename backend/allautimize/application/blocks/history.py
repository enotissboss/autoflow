"""What the history of a run keeps of a step output after the run is finished.

Data of a run live only while it goes on (the engine needs them for templates and to continue
after a wait). When a run is finished, the history keeps a summary instead: what the
automation did and why, and references to the data (ids), not the data themselves.

The summary keeps nothing by default: numbers and yes/no stay, a text becomes «текст, N симв.»,
a list becomes «список, N эл.». A block names the fields that are safe to keep as they are
(:attr:`Block.history_fields`): decisions, ids, names from its own settings.
"""

import json
from typing import Any

__all__ = ["summarize", "MAX_SUMMARY_BYTES"]

#: int: Largest summary of one step output (JSON, bytes); a bigger one is cut.
MAX_SUMMARY_BYTES = 16384
#: int: Elements of an open list (one with allowed fields inside) kept in the summary.
MAX_LIST_ITEMS = 50
#: frozenset[str]: Objects about a person (Telegram ``from``/``user``): even their numbers
#: (the Telegram id of a person) are hidden unless allowed.
PERSON_KEYS = frozenset({"from", "user"})
#: str: Value of a hidden person number.
HIDDEN = "<скрыто>"
#: str: Key of a summary that did not fit :data:`MAX_SUMMARY_BYTES`.
CUT_KEY = "_сводка"


def summarize(output: dict[str, Any], allowed: frozenset[str]) -> dict[str, Any]:
    """Summary of a step output for the history of a finished run.

    Args:
        output: Output of the block (JSON).
        allowed: Paths kept as they are: ``count``, ``message.chat.title``, ``found[].name``
            (``[]`` — each element of a list). A list with an allowed path inside is kept
            open (its first :data:`MAX_LIST_ITEMS` elements with only the allowed fields and
            numbers), another one is only counted.

    Returns:
        The summary, at most :data:`MAX_SUMMARY_BYTES` in JSON.
    """
    summary = _object(output, "", allowed, person=False)
    if _size(summary) <= MAX_SUMMARY_BYTES:
        return summary
    # Too big with the allowed fields: only numbers, yes/no and sizes.
    summary = _object(output, "", frozenset(), person=False)
    if _size(summary) <= MAX_SUMMARY_BYTES:
        return {CUT_KEY: "обрезана: разрешённые поля не поместились", **summary}
    return {CUT_KEY: "обрезана: слишком много полей"}


def _value(value: Any, path: str, allowed: frozenset[str], person: bool) -> Any:
    """Summary of one value at ``path``."""
    if path in allowed:
        return value
    if isinstance(value, dict):
        return _object(value, path, allowed, person)
    if isinstance(value, list):
        prefix = f"{path}[]"
        if any(item == prefix or item.startswith(f"{prefix}.") for item in allowed):
            kept = [_element(item, prefix, allowed, person) for item in value[:MAX_LIST_ITEMS]]
            if len(value) > MAX_LIST_ITEMS:
                kept.append(f"<и ещё {len(value) - MAX_LIST_ITEMS} эл.>")
            return kept
        return f"<список, {len(value)} эл.>"
    if isinstance(value, str):
        return f"<текст, {len(value)} симв.>" if value else ""
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, int | float):
        return HIDDEN if person else value
    return f"<{type(value).__name__}>"


def _object(
    value: dict[str, Any], path: str, allowed: frozenset[str], person: bool
) -> dict[str, Any]:
    """Summary of an object: each field by its own path."""
    return {
        key: _value(
            item,
            f"{path}.{key}" if path else key,
            allowed,
            person or key in PERSON_KEYS,
        )
        for key, item in value.items()
    }


def _element(value: Any, path: str, allowed: frozenset[str], person: bool) -> Any:
    """Element of an open list: only its allowed fields and numbers, without size marks.

    A list of 50 wallets keeps «which one failed and why» and stays small: the address and
    the row of the table are left out, not marked.
    """
    if path in allowed or not isinstance(value, dict):
        return _value(value, path, allowed, person)
    kept: dict[str, Any] = {}
    for key, item in value.items():
        inner = f"{path}.{key}"
        if inner in allowed:
            kept[key] = item
        elif any(name.startswith(f"{inner}.") or name.startswith(f"{inner}[]") for name in allowed):
            kept[key] = _element(item, inner, allowed, person or key in PERSON_KEYS)
        elif isinstance(item, int | float) and not isinstance(item, bool):
            if not (person or key in PERSON_KEYS):
                kept[key] = item
        elif isinstance(item, bool) or item is None:
            kept[key] = item
    return kept


def _size(summary: dict[str, Any]) -> int:
    """Size of a summary in JSON, bytes."""
    return len(json.dumps(summary, ensure_ascii=False, default=str).encode())
