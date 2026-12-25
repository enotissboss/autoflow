"""Condition ``condition.text_contains``: two branches — the text contains a substring or not."""

from typing import ClassVar

from pydantic import Field

from allautimize.application.blocks.base import (
    Block,
    BlockCategory,
    BlockOutput,
    BlockResult,
    BlockSettings,
    ExecutionContext,
    Port,
    template_field,
)

__all__ = ["TextContains", "TextContainsSettings", "TextContainsOutput"]


class TextContainsSettings(BlockSettings):
    """Settings of ``condition.text_contains``."""

    value: str = template_field("Текст для проверки", examples=["{{ n1.message.text }}"])
    contains: str = Field(title="Искомая строка", min_length=1)
    case_sensitive: bool = Field(default=False, title="Учитывать регистр")


class TextContainsOutput(BlockOutput):
    """Output of ``condition.text_contains``."""

    matched: bool = Field(title="Найдено")


class TextContains(Block[TextContainsSettings, TextContainsOutput]):
    """Checks whether a text contains a substring."""

    type: ClassVar[str] = "condition.text_contains"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"case_sensitive"})
    category: ClassVar[BlockCategory] = BlockCategory.CONDITION
    title: ClassVar[str] = "Текст содержит"
    description: ClassVar[str] = (
        "Проверяет, содержит ли текст подстроку. Два выхода — «Да» и «Нет»."
    )
    ports: ClassVar[tuple[Port, ...]] = (Port("true", "Да"), Port("false", "Нет"))
    timeout: ClassVar[float] = 5.0
    Settings = TextContainsSettings
    Output = TextContainsOutput

    async def run(
        self, settings: TextContainsSettings, ctx: ExecutionContext
    ) -> BlockResult[TextContainsOutput]:
        """Go by ``true`` if the substring is found, otherwise by ``false``."""
        value, needle = settings.value, settings.contains
        if not settings.case_sensitive:
            value, needle = value.casefold(), needle.casefold()
        matched = needle in value
        return BlockResult(TextContainsOutput(matched=matched), "true" if matched else "false")
