"""Blocks API models (contract schemas ``BlockDefinition``, ``BlockPort``, ``BlockCategory``)."""

from enum import StrEnum
from typing import Any

from pydantic import Field

from allautimize.core.models.base import BaseModel

__all__ = ["BlockCategory", "BlockPort", "BlockPortOptions", "BlockDefinition"]


class BlockCategory(StrEnum):
    """Contract schema ``BlockCategory``."""

    TRIGGER = "trigger"
    CONDITION = "condition"
    ACTION = "action"
    TRANSFORM = "transform"


class BlockPort(BaseModel):
    """Contract schema ``BlockPort``."""

    id: str = Field(description="Значение для edge.source_port")
    title: str


class BlockPortOptions(BaseModel):
    """Contract schema ``BlockPortOptions``: outputs from a list in the settings of a node."""

    setting: str = Field(description="Список в настройках: его элементы — подписи выходов")
    prefix: str = Field(description="id выходов: <prefix>1, <prefix>2… по порядку элементов")
    extra: list[BlockPort] = Field(description="Выходы после списка («Другое», «Время вышло»)")
    limit: int = Field(description="Сколько элементов списка становятся выходами")


class BlockDefinition(BaseModel):
    """Contract schema ``BlockDefinition``."""

    type: str = Field(description="Стабильный идентификатор блока")
    version: int
    category: BlockCategory
    title: str
    description: str
    credential_type: str | None = Field(
        description="Какой тип подключения нужен блоку (для выпадающего списка credential_id)"
    )
    ports: list[BlockPort] = Field(description="Выходы блока")
    port_options: BlockPortOptions | None = Field(
        default=None, description="Выходы из настроек узла (v0.16); тогда ports — только extra"
    )
    #: Any: JSON Schema, its shape is defined by the block.
    settings_schema: dict[str, Any] = Field(description="JSON Schema настроек блока")
    #: Any: JSON Schema, its shape is defined by the block.
    output_schema: dict[str, Any] = Field(description="JSON Schema выходных данных блока")
