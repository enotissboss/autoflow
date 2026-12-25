"""Values of templates for conditions and lists: text, numbers, paths and comparisons.

A template that is the whole value keeps the type (``{{ n2.count }}`` → ``int``), so the
fields of conditions take any JSON value and turn it into text or a number here.
Pure functions: no I/O.
"""

import json
import re
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any

from pydantic import BeforeValidator, Field

from allautimize.application.blocks.base import FatalError

__all__ = [
    "render_items",
    "render_item_value",
    "OPERATORS",
    "NUMERIC_OPERATORS",
    "TextValue",
    "ListValue",
    "list_template_field",
    "as_text",
    "parse_number",
    "get_path",
    "compare",
]

#: dict[str, str]: Operators of a comparison → titles in the form.
OPERATORS = {
    "lt": "меньше (<)",
    "le": "меньше или равно (≤)",
    "gt": "больше (>)",
    "ge": "больше или равно (≥)",
    "eq": "равно (=)",
    "ne": "не равно (≠)",
    "contains": "содержит",
    "not_contains": "не содержит",
    "empty": "пусто",
    "not_empty": "не пусто",
}
#: frozenset[str]: Operators that need two numbers.
NUMERIC_OPERATORS = frozenset({"lt", "le", "gt", "ge"})
#: frozenset[str]: Operators without the second value.
_UNARY = frozenset({"empty", "not_empty"})
#: re.Pattern: A number after spaces are removed: ``-1234``, ``1.234,5``, ``1,234.5``, ``+5``.
_NUMBER = re.compile(r"^[+-]?(\d[\d.,]*|[.,]\d+)$")


def as_text(value: Any) -> str:
    """Text of a value: ``None`` — empty, lists and objects — JSON, numbers — as written."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value)


#: Settings field of text that takes any value of a template (numbers, ``None``) as text.
TextValue = Annotated[str, BeforeValidator(as_text)]


def _as_list(value: Any) -> list[Any]:
    """A list of a template (``{{ n2.rows }}``), or a JSON list typed by hand.

    Raises:
        ValueError: The value is not a list.
    """
    if isinstance(value, list):
        return value
    if isinstance(value, str) and value.strip().startswith("["):
        try:
            parsed = json.loads(value)
        except ValueError:
            parsed = None
        if isinstance(parsed, list):
            return parsed
    raise ValueError("Ожидается список: укажите шаблон, например {{ n2.rows }}")


#: Settings field of a list: the value of a template that is a list of a block output.
ListValue = Annotated[list[Any], BeforeValidator(_as_list)]


def list_template_field(title: str, **kwargs: Any) -> Any:
    """Settings field of a list typed as a template (``{{ n2.rows }}``): a text input on the site.

    Args:
        title: Label of the field.
        **kwargs: Other arguments of ``pydantic.Field``.
    """

    def extra(schema: dict[str, Any]) -> None:
        schema.pop("items", None)
        schema["type"] = "string"
        schema["x-template"] = True

    return Field(title=title, json_schema_extra=extra, **kwargs)


def parse_number(value: Any) -> Decimal | None:
    """Number of a value: a JSON number or a text like ``1 234,5`` / ``1,234.5`` / ``0.5``.

    Spaces (also non-breaking) and ``_`` are separators of thousands. When both ``,`` and
    ``.`` are present, the last one is the decimal point; a single ``,`` is the decimal
    point too (``12,5``), several ``,`` — thousands (``1,234,567``).

    Returns:
        The number, or ``None`` if the value is not a number.
    """
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float, Decimal)):
        return Decimal(str(value))
    if not isinstance(value, str):
        return None
    text = re.sub(r"[\s  _]", "", value)
    if not _NUMBER.match(text):
        return None
    commas, dots = text.count(","), text.count(".")
    if commas and dots:
        decimal_point = "," if text.rfind(",") > text.rfind(".") else "."
        thousands = "." if decimal_point == "," else ","
        text = text.replace(thousands, "").replace(decimal_point, ".")
    elif commas:
        text = text.replace(",", ".") if commas == 1 else text.replace(",", "")
    elif dots > 1:
        text = text.replace(".", "")
    try:
        return Decimal(text)
    except InvalidOperation:
        return None


def get_path(value: Any, path: str) -> Any:
    """Field of a value by a dotted path: ``row.Лимит``, ``items.0.balance``; empty — the value.

    Raises:
        FatalError: No such field.
    """
    current = value
    for part in (part for part in path.strip().split(".") if part):
        if isinstance(current, dict) and part in current:
            current = current[part]
        elif isinstance(current, list) and part.isdigit() and int(part) < len(current):
            current = current[int(part)]
        else:
            raise FatalError(f"Нет поля «{path}»")
    return current


#: re.Pattern: ``{{ item.row.Мин баланс }}``, ``{{ index }}``: an element of a list and its number.
#: Keys are any text without dots and braces — headers of a sheet.
_ITEM_TEMPLATE = re.compile(r"\{\{\s*(item|index)((?:\.[^.{}]+)*?)\s*\}\}")


def render_items(template: Any, data: dict[str, Any]) -> Any:
    """Substitute ``{{ item.… }}`` / ``{{ index }}`` of one element of a list in a template.

    A template that is one reference keeps the type of the value; in a longer string the
    value becomes text (``700.0`` → ``700``).

    Args:
        template: Line template of a list block.
        data: ``{"item": element, "index": number}``.

    Raises:
        FatalError: The element has no such field.
    """
    if not isinstance(template, str):
        return template

    def value_of(match: re.Match[str]) -> Any:
        path = ".".join(part.strip() for part in match.group(2).split(".") if part.strip())
        try:
            return get_path(data[match.group(1)], path)
        except FatalError:
            raise FatalError(f"Не найдено поле {match.group(1)}.{path}") from None

    whole = _ITEM_TEMPLATE.fullmatch(template.strip())
    if whole is not None:
        return value_of(whole)
    return _ITEM_TEMPLATE.sub(lambda match: as_text(value_of(match)), template)


def render_item_value(value: Any, data: dict[str, Any]) -> Any:
    """:func:`render_items` in every text of a value: a list of «Параметры», a record.

    Raises:
        FatalError: The element has no such field.
    """
    if isinstance(value, str):
        return render_items(value, data)
    if isinstance(value, dict):
        return {key: render_item_value(item, data) for key, item in value.items()}
    if isinstance(value, list):
        return [render_item_value(item, data) for item in value]
    return value


def _is_empty(value: Any) -> bool:
    """``None``, an empty or blank text, an empty list or object."""
    if value is None:
        return True
    if isinstance(value, str):
        return not value.strip()
    if isinstance(value, (list, dict)):
        return not value
    return False


def compare(left: Any, operator: str, right: Any = None) -> bool:
    """Check ``left <operator> right``.

    Numbers are compared as numbers (texts like ``1 234,5`` too); ``eq``/``ne`` of non-numbers
    compare texts without spaces at the ends; ``contains`` ignores the case.

    Raises:
        FatalError: Unknown operator, or ``<``/``>`` of a value that is not a number.
    """
    if operator not in OPERATORS:
        raise FatalError(f"Неизвестное сравнение «{operator}»")
    if operator in _UNARY:
        return _is_empty(left) == (operator == "empty")
    if operator in ("contains", "not_contains"):
        found = as_text(right).casefold() in as_text(left).casefold()
        return found == (operator == "contains")
    left_number, right_number = parse_number(left), parse_number(right)
    if left_number is not None and right_number is not None:
        return {
            "lt": left_number < right_number,
            "le": left_number <= right_number,
            "gt": left_number > right_number,
            "ge": left_number >= right_number,
            "eq": left_number == right_number,
            "ne": left_number != right_number,
        }[operator]
    if operator in NUMERIC_OPERATORS:
        bad = left if left_number is None else right
        raise FatalError(f"Не число: «{as_text(bad)[:100]}»")
    same = as_text(left).strip() == as_text(right).strip()
    return same == (operator == "eq")
