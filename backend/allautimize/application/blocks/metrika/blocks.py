"""Yandex Metrica block: an offline conversion (a lead from the bot shows in reports)."""

import secrets
import time
from datetime import datetime
from typing import Any, ClassVar
from uuid import UUID

from pydantic import Field

from allautimize.application.blocks.base import (
    BlockOutput,
    BlockResult,
    BlockSettings,
    FatalError,
    HttpClient,
    choice_field,
    credential_field,
    template_field,
)
from allautimize.application.blocks.credential_kinds import METRIKA_CREDENTIAL
from allautimize.application.blocks.http.service import ServiceBlock, options_field, to_number
from allautimize.application.blocks.metrika.api import call

__all__ = ["MetrikaConversion", "MetrikaConversionSettings"]

_ID_TYPES = {"CLIENT_ID": "ClientID посетителя", "YCLID": "yclid (клик из Директа)"}


class MetrikaConversionSettings(BlockSettings):
    """Settings of ``metrika.offline_conversion``."""

    credential_id: UUID = credential_field("Яндекс.Метрика")
    id_type: str = choice_field("Кто совершил", _ID_TYPES, "CLIENT_ID")
    client_id: str = template_field(
        "ClientID или yclid",
        min_length=1,
        description="Передайте его с сайта, например в ссылке на бота: ?start=<ClientID>",
    )
    target: str = options_field(
        "Цель (идентификатор JavaScript-цели)", "metrika.goals", min_length=1
    )
    price: str = template_field("Ценность, ₽ (необязательно)", default="")
    when: str = template_field(
        "Когда (пусто — сейчас)", default="", description="Дата и время, например 2026-10-25T14:30"
    )


class MetrikaConversionOutput(BlockOutput):
    """Output of ``metrika.offline_conversion``."""

    upload_id: int = Field(default=0, title="ID загрузки")
    status: str = Field(default="", title="Статус загрузки")


def _unix(value: str) -> int:
    """Unix time of a date; empty — now.

    Raises:
        FatalError: Not a date.
    """
    value = value.strip()
    if not value:
        return int(time.time())
    if value.isdigit():
        return int(value)
    try:
        return int(datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp())
    except ValueError as error:
        raise FatalError(f"«Когда»: «{value[:40]}» — не дата") from error


class MetrikaConversion(ServiceBlock[MetrikaConversionSettings, MetrikaConversionOutput]):
    """Sends an offline conversion to a counter of Yandex Metrica."""

    type: ClassVar[str] = "metrika.offline_conversion"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"price", "when"})
    title: ClassVar[str] = "Яндекс.Метрика: офлайн-конверсия"
    description: ClassVar[str] = (
        "Отмечает в Метрике достижение цели посетителем — например, заявку из бота. "
        "Конверсия видна в отчётах и учитывается Директом."
    )
    credential_type: ClassVar[str | None] = METRIKA_CREDENTIAL
    Settings = MetrikaConversionSettings
    Output = MetrikaConversionOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"status"})

    async def call(
        self, http: HttpClient, data: dict[str, Any], settings: MetrikaConversionSettings
    ) -> BlockResult[MetrikaConversionOutput]:
        """``POST /counter/{id}/offline_conversions/upload`` with one CSV row."""
        client_id = settings.client_id.strip()
        target = settings.target.strip()
        if "," in client_id or "," in target or "\n" in client_id or "\n" in target:
            raise FatalError("ClientID и цель не могут содержать запятые и переносы строк")
        price = to_number(settings.price, "Ценность")
        header = "ClientId" if settings.id_type == "CLIENT_ID" else "Yclid"
        rows = f"{header},Target,DateTime" + (",Price,Currency" if price is not None else "")
        line = f"{client_id},{target},{_unix(settings.when)}"
        if price is not None:
            line += f",{price:g},RUB"
        csv = f"{rows}\n{line}\n".encode()
        boundary = f"autoflow{secrets.token_hex(8)}"
        body = (
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
                f'filename="conversions.csv"\r\nContent-Type: text/csv\r\n\r\n'
            ).encode()
            + csv
            + f"\r\n--{boundary}--\r\n".encode()
        )
        answer = await call(
            http,
            data,
            "POST",
            f"/counter/{int(data['counter_id'])}/offline_conversions/upload",
            params=[("client_id_type", settings.id_type)],
            content=body,
            content_type=f"multipart/form-data; boundary={boundary}",
        )
        uploading = (answer or {}).get("uploading") or {}
        return BlockResult(
            MetrikaConversionOutput(
                upload_id=int(uploading.get("id") or 0), status=str(uploading.get("status") or "")
            )
        )
