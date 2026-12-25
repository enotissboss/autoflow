"""collect_response_new.py — Pydantic v2-optimized response control_bot with IDE-safe typing."""

from __future__ import annotations

import json
import typing
from functools import lru_cache, partial, wraps
from types import NoneType, UnionType
from typing import (
    Any,
    Awaitable,
    Callable,
    Mapping,
    TypeVar,
    Union,
    cast,
    get_args,
    get_origin,
    get_type_hints,
)

from asyncpg import Record
from pydantic import BaseModel, StrictStr, TypeAdapter

from allautimize.application.repositories.postgresql.handlers.handle_exception import handle_exception
from allautimize.core.models.exceptions.repository import EmptyResult

__all__: list[str] = ["collect_response"]

T_Model = TypeVar("T_Model", bound=BaseModel)

F = TypeVar("F", bound=Callable[..., Awaitable[Any]])


@lru_cache(maxsize=64)
def _adapter(schema: Any) -> TypeAdapter:
    """Return a cached TypeAdapter for the given schema.

    Args:
        schema: Pydantic schema or typing annotation.

    Returns:
        TypeAdapter: Cached adapter instance.
    """
    return TypeAdapter(schema)  # type: ignore[arg-type]


def collect_response(
    fn: Callable | None = None,
    ensure_listed_result: bool = False,
) -> Callable:
    """Collect response from the database and convert it to the model.

    Args:
        fn (callable): Target function that contains a query in postgresql.
        ensure_listed_result (bool): Ensure that list result is not empty.

    Returns:
        The model that is specified in type hints of `fn`.

    Raises:
        EmptyResult: when query of fn is not Optional or None, and it's result is Falsy.
    """
    if fn is None:
        return partial(
            _collect_response,
            ensure_listed_result=ensure_listed_result,
        )
    return _collect_response(fn)


def _collect_response(fn: F, ensure_listed_result: bool = False) -> F:
    """Validate DB results into Pydantic models based on the function's return type.

    Notes:
        - Keeps the original function/method signature for IDEs by casting the wrapper
          back to the same type as `fn`.
        - Works for both functions and instance methods.

    Args:
        fn: Async function performing a DB call.
        ensure_listed_result: Ensure that list is not empty if result output is a list.

    Returns:
        The same callable type as `fn`, with runtime validation injected.
    """

    @wraps(fn)  # type: ignore
    @handle_exception
    async def inner(*args: Any, **kwargs: Any) -> Any:
        raw = await fn(*args, **kwargs)
        return _process(fn, raw, ensure_listed_result=ensure_listed_result)

    return cast(F, inner)


def _process(fn: Callable[..., Any], resp: Any, ensure_listed_result: bool) -> Any:
    """Process a raw DB response according to the function's return annotation.

    Args:
        fn: Target function whose return annotation drives validation.
        resp: Raw DB response payload.
        ensure_listed_result: Ensure that list is not empty if result output is a list.

    Returns:
        Any: Validated value matching the annotated return type.

    Raises:
        EmptyResult: When a non-optional single model is expected but no rows are returned.
    """
    ann = _return_annotation(fn)
    if ann in (None, NoneType):
        return None

    origin = get_origin(ann)
    is_empty = _is_empty(resp)

    # Optional[T] / Union[T, None]
    if origin in (Union, UnionType):
        inner = _unwrap_optional(ann)
        if is_empty:
            return None
        cleaned = _coerce(resp, ann)
        return _adapter(inner).validate_python(cleaned)

    if origin in (list, set, frozenset, tuple):
        if is_empty and ensure_listed_result:
            raise EmptyResult

        if is_empty:
            return origin()

        cleaned = _coerce(resp, ann)

        return _adapter(ann).validate_python(cleaned)

    if is_empty:
        raise EmptyResult

    cleaned = _coerce(resp, ann)
    return _adapter(ann).validate_python(cleaned)


def _unwrap_optional(tp: Any) -> Any:
    """Return the non-None inner type from Optional/Union.

    Args:
        tp: Optional[T] or Union[T, None].

    Returns:
        Any: Inner type T.
    """
    if get_origin(tp) in (Union, UnionType):
        args = get_args(tp)
        for a in args:
            if a is not NoneType:
                return a
    return tp


def _return_annotation(fn: Callable[..., Any]) -> Any:
    """Fetch function return annotation robustly."""
    return get_type_hints(fn).get("return", NoneType)


def _is_empty(x: Any) -> bool:
    """Check whether a DB response is empty."""
    return x in (None, [], (), set(), frozenset())


def _coerce(obj: Any, ann: Any) -> Any:  # noqa
    """Normalize DB-native structures to Python primitives for validation."""
    if isinstance(obj, memoryview):
        return obj.tobytes()

    if isinstance(obj, str):
        try:
            parsed = json.loads(obj)
            return _coerce(parsed, ann)
        except json.JSONDecodeError:
            return obj

    if isinstance(obj, Record):
        # Для Record преобразуем в dict и обрабатываем для строковых полей
        record_dict = dict(obj)
        data = {}

        for key, value in record_dict.items():
            try:
                data[key] = json.loads(value)
            except Exception:
                data[key] = value

        return _process_record_for_model(data, ann)

    if isinstance(obj, dict):
        return _convert_data_based_on_annotation(obj, ann)

    if isinstance(obj, Mapping):
        return {k: _convert_data_based_on_annotation(v, ann) for k, v in obj.items()}

    if isinstance(obj, (list, tuple)):
        # Для списков Records
        if obj and isinstance(obj[0], Record):
            records = []

            for record in obj:
                record_dict = dict(record)
                data = {}

                for key, value in record_dict.items():
                    try:
                        data[key] = json.loads(value)
                    except Exception:
                        data[key] = value

                records.append(data)

            return [_process_record_for_model(record, ann) for record in records]
        return type(obj)(_convert_data_based_on_annotation(v, ann) for v in obj)

    if isinstance(obj, (set, frozenset)):
        return type(obj)(_convert_data_based_on_annotation(v, ann) for v in obj)

    return obj


def _process_record_for_model(record_dict: dict, annotation: Any) -> dict:
    """Обрабатывает Record для конкретной модели, конвертируя типы."""
    result = {}

    if typing.get_origin(annotation) is list:
        annotation = typing.get_args(annotation)[0]

    # Если аннотация - это модель Pydantic
    if hasattr(annotation, "model_fields"):
        for key, value in record_dict.items():
            if key in annotation.model_fields:
                field_annotation = annotation.model_fields[key].annotation
                # Конвертируем числа в строки для строковых полей
                if _is_string_annotation(field_annotation) and value:
                    result[key] = str(value)
                else:
                    result[key] = value
            else:
                result[key] = value
    else:
        # Если аннотация не модель, просто возвращаем dict
        result = record_dict

    return result


def _is_string_annotation(annotation: Any) -> bool:
    """Проверяет, является ли аннотация строковым типом."""
    if annotation is str or annotation is StrictStr:
        return True

    # Для Optional[str] и Union[str, None]
    if hasattr(annotation, "__origin__") and annotation.__origin__ is Union:
        return any(_is_string_annotation(arg) for arg in get_args(annotation))

    return False


def _convert_data_based_on_annotation(data, annotation):
    """Рекурсивно конвертирует данные в зависимости от аннотации типа."""

    # Базовый случай: если data не контейнер, просто конвертируем если нужно
    if not isinstance(data, (dict, list)):
        return _convert_simple_value_based_on_annotation(data, annotation)

    # Для словарей
    if isinstance(data, dict):
        # Если аннотация - это модель Pydantic
        if hasattr(annotation, "model_fields"):
            result = {}
            for key, value in data.items():
                if key in annotation.model_fields:
                    field_annotation = annotation.model_fields[key].annotation
                    result[key] = _convert_data_based_on_annotation(value, field_annotation)
                else:
                    result[key] = value
            return result

        # Если аннотация - это Dict[K, V]
        elif hasattr(annotation, "__origin__") and annotation.__origin__ is dict:
            key_ann, value_ann = get_args(annotation)
            return {
                _convert_data_based_on_annotation(k, key_ann): _convert_data_based_on_annotation(
                    v, value_ann
                )
                for k, v in data.items()
            }

        # Просто dict без конкретных типов
        else:
            return {k: _convert_data_based_on_annotation(v, Any) for k, v in data.items()}

    # Для списков
    elif isinstance(data, list):
        # Если аннотация - это List[T]
        if hasattr(annotation, "__origin__") and annotation.__origin__ is list:
            item_annotation = get_args(annotation)[0] if get_args(annotation) else Any
            return [_convert_data_based_on_annotation(item, item_annotation) for item in data]

        # Просто list без конкретного типа
        else:
            return [_convert_data_based_on_annotation(item, Any) for item in data]

    return data


def _convert_simple_value_based_on_annotation(value, annotation):
    """Конвертирует простые значения на основе аннотации типа."""
    if value is None:
        return None

    # Проверяем, является ли аннотация строковым типом
    if _is_string_annotation(annotation) and isinstance(value, (int, float)):
        return str(value)

    return value
