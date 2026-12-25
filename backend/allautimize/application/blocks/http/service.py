"""Shared parts of the blocks of ready services (Bitrix24, Notion, amoCRM, Yandex Metrica).

A service block = an API module (``blocks/<service>/api.py``: requests and errors in Russian)
and thin blocks over it. They all go through :meth:`ExecutionContext.http`.
"""

import json
from abc import abstractmethod
from typing import Any, ClassVar, TypeVar

from pydantic import Field, field_validator

from allautimize.application.blocks.base import (
    Block,
    BlockCategory,
    BlockOutput,
    BlockResult,
    BlockSettings,
    ExecutionContext,
    FatalError,
    HttpClient,
)

__all__ = [
    "ServiceBlock",
    "FieldValue",
    "options_field",
    "plain",
    "to_number",
    "json_body",
]

ServiceSettingsT = TypeVar("ServiceSettingsT", bound=BlockSettings)
ServiceOutputT = TypeVar("ServiceOutputT", bound=BlockOutput)


class FieldValue(BlockSettings):
    """A field of a record: its name (or code) and a value with data of earlier blocks."""

    name: str = Field(title="Поле", min_length=1, max_length=200)
    # Any: a whole template keeps its type (a number stays a number).
    value: Any = Field(
        default="", title="Значение", json_schema_extra={"x-template": True, "type": "string"}
    )

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        return value.strip()


def options_field(
    title: str, kind: str, parent: str | None = None, default: str | None = None, **kwargs: Any
) -> Any:
    """A field whose values come from the service (a pipeline, a stage, a database).

    The form shows a list loaded by ``POST /credentials/{id}/options {kind, parent}``; the
    schema keeps the id. ``parent`` — the field whose value the list depends on (stages of a
    pipeline).
    """
    extra: dict[str, Any] = {"x-options": {"kind": kind, **({"parent": parent} if parent else {})}}
    if default is None:
        return Field(title=title, json_schema_extra=extra, **kwargs)
    return Field(default=default, title=title, json_schema_extra=extra, **kwargs)


def plain(value: Any) -> str:
    """Text of a value for a service field."""
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, bool):
        return "да" if value else "нет"
    return str(value)


def to_number(value: Any, field: str) -> float | None:
    """A number of a field; empty — ``None``.

    Raises:
        FatalError: Not a number.
    """
    if value is None or (isinstance(value, str) and not value.strip()):
        return None
    if isinstance(value, bool):
        raise FatalError(f"«{field}»: ожидается число")
    if isinstance(value, (int, float)):
        return float(value)
    try:
        return float(str(value).replace(" ", "").replace(",", "."))
    except ValueError as error:
        raise FatalError(f"«{field}»: «{str(value)[:40]}» — не число") from error


def json_body(data: Any) -> bytes:
    """JSON body of a request."""
    return json.dumps(data, ensure_ascii=False).encode()


class ServiceBlock(Block[ServiceSettingsT, ServiceOutputT]):
    """Action with a service of a credential: its secret fields and HTTP."""

    category: ClassVar[BlockCategory] = BlockCategory.ACTION
    timeout: ClassVar[float] = 45.0

    async def run(
        self, settings: ServiceSettingsT, ctx: ExecutionContext
    ) -> BlockResult[ServiceOutputT]:
        """Get the secret of the credential and HTTP, then call the service.

        Raises:
            FatalError: No such credential, the service rejected the request.
            RetryableError: The service is unavailable or asks to wait.
        """
        credential_id = getattr(settings, "credential_id")
        data = await ctx.credential(credential_id, str(self.credential_type))
        return await self.call(await ctx.http(), data, settings)

    @abstractmethod
    async def call(
        self, http: HttpClient, data: dict[str, Any], settings: ServiceSettingsT
    ) -> BlockResult[ServiceOutputT]:
        """One function of the service.

        Args:
            http: HTTP of the run.
            data: Secret fields of the credential.
            settings: Settings of the node after templates.
        """
