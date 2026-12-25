"""Templates ``{{ node_id.path }}`` in node settings: data of earlier nodes.

Only paths, no code is executed. A string that is one template keeps the type of the value
(``"{{ n1.message.chat.id }}"`` → ``int``); in a longer string the value becomes text.

``{{ item.… }}`` and ``{{ index }}`` (:data:`ITEM_REFS`) are not nodes: they are the element of
a list in the line template of «Текст по списку», which renders them itself.
"""

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from allautimize.application.blocks.base import FatalError

__all__ = ["TemplateRef", "find_references", "render", "has_template", "ITEM_REFS"]

#: frozenset[str]: Templates of a list element, not of nodes: ``{{ item.x }}``, ``{{ index }}``.
ITEM_REFS = frozenset({"item", "index"})

#: re.Pattern: ``{{ n1.message.text }}``: a node id and dotted keys or list indexes.
_TEMPLATE = re.compile(r"\{\{\s*([A-Za-z0-9_-]+)((?:\.[A-Za-z0-9_-]+)*)\s*\}\}")


@dataclass(frozen=True)
class TemplateRef:
    """Reference of a template: a node and the path in its output."""

    node_id: str
    path: tuple[str, ...]

    def __str__(self) -> str:
        return ".".join((self.node_id, *self.path))


def _ref(match: re.Match[str]) -> TemplateRef:
    """Reference of one template match."""
    path = tuple(part for part in match.group(2).split(".") if part)
    return TemplateRef(match.group(1), path)


def has_template(value: Any) -> bool:
    """Whether a value is a string with a template."""
    return isinstance(value, str) and _TEMPLATE.search(value) is not None


def find_references(value: Any) -> list[TemplateRef]:
    """All template references in a value (strings inside dicts and lists too)."""
    if isinstance(value, str):
        return [_ref(match) for match in _TEMPLATE.finditer(value)]
    if isinstance(value, Mapping):
        return [ref for item in value.values() for ref in find_references(item)]
    if isinstance(value, list):
        return [ref for item in value for ref in find_references(item)]
    return []


def _resolve(ref: TemplateRef, outputs: Mapping[str, Any]) -> Any:
    """Value of a reference in the outputs of the run.

    Raises:
        FatalError: No such node output or field.
    """
    if ref.node_id not in outputs:
        raise FatalError(f"Нет данных узла {ref.node_id}")
    value = outputs[ref.node_id]
    for part in ref.path:
        if isinstance(value, Mapping) and part in value:
            value = value[part]
        elif isinstance(value, list) and part.isdigit() and int(part) < len(value):
            value = value[int(part)]
        else:
            raise FatalError(f"Не найдено поле {ref}")
    return value


def _as_text(value: Any) -> str:
    """Value inside a longer string: ``None`` — empty, ``700.0`` — ``700``."""
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


def render(value: Any, outputs: Mapping[str, Any], keep: frozenset[str] = frozenset()) -> Any:
    """Substitute templates in a value.

    Args:
        value: Settings of a node or a part of them.
        outputs: ``node_id`` → output of the node (JSON-like) in the current run.
        keep: Names whose templates stay as they are (:data:`ITEM_REFS` for a list block).

    Returns:
        A copy of the value with templates replaced.

    Raises:
        FatalError: A template refers to a missing node or field.
    """
    if isinstance(value, str):
        whole = _TEMPLATE.fullmatch(value.strip())
        if whole is not None:
            ref = _ref(whole)
            return value if ref.node_id in keep else _resolve(ref, outputs)

        def substitute(match: re.Match[str]) -> str:
            ref = _ref(match)
            return match.group(0) if ref.node_id in keep else _as_text(_resolve(ref, outputs))

        return _TEMPLATE.sub(substitute, value)
    if isinstance(value, Mapping):
        return {key: render(item, outputs, keep) for key, item in value.items()}
    if isinstance(value, list):
        return [render(item, outputs, keep) for item in value]
    return value
