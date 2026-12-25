"""new_collect_response.py

Robust, fully‑typed replacement for the original ``collect_response``.
Handles mixed Redis payloads (JSON, primitives, memoryview, sets, etc.)
and validates against Pydantic models when requested.
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, time
from functools import wraps
from typing import Any, Awaitable, Callable, ParamSpec, TypeVar

from pydantic import TypeAdapter, ValidationError

from allautimize.application.repositories.redis.handlers.handle_exception import handle_exception
from allautimize.core.models.base import Model
from allautimize.core.models.exceptions.repository import DriverError, EmptyResult

__all__: list[str] = ["collect_response"]

logger = logging.getLogger(__name__)

# ────────────────────────── generics ──────────────────────────
T_Model = TypeVar("T_Model", bound=Model)  # type: ignore
P = ParamSpec("P")
Wrapped = TypeVar("Wrapped", bound=Callable[..., Awaitable[Any]])

AUTO_PURGE_CACHE_ERRORS: bool = False


# ───────────────────── decorator entry‑point ──────────────────
def collect_response(fn: Callable[P, Awaitable[Any]]) -> Callable[P, Awaitable[Any]]:
    """Decorate a repository method that reads raw values from Redis.

    The wrapped function **must** accept a ``result_model`` keyword
    argument when the caller expects the response to be converted to a
    Pydantic model (or a list of models).

    Args:
        fn: Asynchronous function that returns the raw Redis value.

    Returns:
        A callable with identical signature that converts the Redis
        payload into the requested Pydantic model, or into an
        appropriate Python primitive when no model is supplied.

    Raises:
        EmptyResult: The Redis query returned an empty or falsy value.
        DriverError: Cached value does not conform to the expected
            Pydantic schema.
    Behaviour:
        * When ``result_model`` kw‑arg is supplied, the payload is validated
          against that model (single instance or list[...] is allowed).
        * When no model is supplied, the payload is coerced to the most
          appropriate Python type and returned unchanged.
        * ``EmptyResult`` is raised for empty replies.
        * ``DriverError`` is raised (and optionally the key is deleted)
          when validation fails.
    """

    @wraps(fn)  # type: ignore
    @handle_exception
    async def inner(*args: P.args, **kwargs: P.kwargs) -> Any:  # noqa: ANN401
        raw_resp: Any = await fn(*args, **kwargs)
        if raw_resp in (None, b"", [], {}, (), set(), frozenset()):
            raise EmptyResult

        value: Any = _coerce_redis_value(raw_resp)

        if (result_model := kwargs.get("result_model")) is not None:
            try:
                adapter: TypeAdapter = TypeAdapter(result_model)  # type: ignore[arg-type]
                return adapter.validate_python(value)
            except ValidationError as exc:
                raise DriverError("Cached value failed schema validation") from exc

        return value

    return inner  # type: ignore[return-value]


# ────────────────────────── helpers ───────────────────────────
def _coerce_redis_value(obj: Any) -> Any:  # noqa
    """Convert a raw Redis reply into an idiomatic Python object.

    The conversion rules are:

    * ``bytes`` / ``bytearray`` → attempt UTF‑8 decode, then:
        * JSON → ``json.loads``
        * ``true``/``false`` → ``bool``
        * integer / float literal → ``int`` / ``float``
        * ISO‑8601 date/time → ``datetime`` / ``date`` / ``time``
        * otherwise return the decoded ``str``
    * ``memoryview`` → ``bytes``
    * ``list`` / ``tuple`` → element‑wise coercion
    * ``dict`` → value‑wise coercion
    * other primitives are returned unchanged

    Args:
        obj: Raw value retrieved from Redis.

    Returns:
        Python representation suitable for downstream use.
    """
    if obj is None or isinstance(obj, (int, float, bool, str, datetime, date, time)):
        return obj

    if isinstance(obj, memoryview):
        return obj.tobytes()

    if isinstance(obj, (bytes, bytearray)):
        try:
            text: str = obj.decode("utf-8")
        except UnicodeDecodeError:
            return obj if isinstance(obj, bytes) else bytes(obj)

        if _looks_like_json(text):
            try:
                return json.loads(text)
            except json.JSONDecodeError as exc:
                logger.error("json.loads failed: %s", exc)

        lower = text.lower()
        if lower in {"true", "false"}:
            return lower == "true"

        for cast in (int, float):
            try:
                return cast(text)
            except ValueError:
                continue

        if (dt := _try_parse_iso_datetime(text)) is not None:
            return dt

        return text

    if isinstance(obj, (list, tuple)):
        coerced = [_coerce_redis_value(v) for v in obj]
        return type(obj)(coerced)

    if isinstance(obj, (set, frozenset)):
        coerced = {_coerce_redis_value(v) for v in obj}  # type: ignore
        return type(obj)(coerced)

    if isinstance(obj, dict):
        return {k: _coerce_redis_value(v) for k, v in obj.items()}

    return obj  # unknown / custom class – leave untouched


def _looks_like_json(text: str) -> bool:
    """Heuristic test for JSON payloads.

    Args:
        text: Candidate string.

    Returns:
        ``True`` if *text* begins and ends with matching JSON brackets.
    """
    stripped: str = text.lstrip()
    return (stripped.startswith("{") and stripped.endswith("}")) or (
        stripped.startswith("[") and stripped.endswith("]")
    )


def _try_parse_iso_datetime(text: str) -> datetime | date | time | None:
    """Attempt to parse *text* as an ISO‑8601 datetime, date or time.

    Args:
        text: String to parse.

    Returns:
        Parsed temporal object, or ``None`` if parsing fails.
    """
    for parser in (datetime.fromisoformat, date.fromisoformat, time.fromisoformat):
        try:
            return parser(text)  # type: ignore
        except (TypeError, ValueError):
            continue
    return None
