"""Base of the data blocks: no services, no network, instant."""

from typing import Any, ClassVar, Generic

from pydantic import field_validator

from allautimize.application.blocks.base import (
    Block,
    BlockCategory,
    BlockSettings,
    OutputT,
    SettingsT,
)

__all__ = ["DataBlock", "DataSettings", "format_number"]


class DataBlock(Block[SettingsT, OutputT], Generic[SettingsT, OutputT]):
    """Counts or changes values; the context is not used."""

    category: ClassVar[BlockCategory] = BlockCategory.TRANSFORM
    timeout: ClassVar[float] = 5.0


class DataSettings(BlockSettings):
    """Settings of a data block: a whole template may give a boolean — keep it as text."""

    @field_validator("*", mode="before")
    @classmethod
    def _scalars_as_text(cls, value: Any, info: Any) -> Any:
        """``{{ n1.has_photo }}`` gives a boolean: a text field takes it as «true»/«false»."""
        field = cls.model_fields.get(info.field_name)
        if field is not None and field.annotation is str and isinstance(value, bool):
            return "true" if value else "false"
        return value


def format_number(value: float) -> str:
    """Number for a message: «1200», «1200,5» (no trailing zeros, comma as in Russian)."""
    if value == int(value) and abs(value) < 1e15:
        return str(int(value))
    return f"{value:.10f}".rstrip("0").rstrip(".").replace(".", ",")
