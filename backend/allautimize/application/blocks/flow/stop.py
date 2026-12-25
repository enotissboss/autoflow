"""Block ``flow.stop`` («Завершить»): ends the run, successfully or with an error and a text."""

from typing import ClassVar

from pydantic import Field, field_validator

from allautimize.application.blocks.base import (
    STOP_PORT,
    Block,
    BlockCategory,
    BlockOutput,
    BlockResult,
    BlockSettings,
    ExecutionContext,
    FatalError,
    Port,
    choice_field,
    template_field,
)

__all__ = ["Stop", "StopSettings"]

_STATUSES = {"success": "успешно", "error": "с ошибкой"}


class StopSettings(BlockSettings):
    """Settings of ``flow.stop``."""

    status: str = choice_field("Как завершить", _STATUSES, "success")
    message: str = template_field("Текст в истории", default="", max_length=500)

    @field_validator("status")
    @classmethod
    def _known(cls, value: str) -> str:
        if value not in _STATUSES:
            raise ValueError("Выберите вариант из списка")
        return value


class StopOutput(BlockOutput):
    """Output of ``flow.stop``."""

    message: str = Field(default="", title="Текст")


class Stop(Block[StopSettings, StopOutput]):
    """Stops the whole run: the blocks left (other branches too) are skipped."""

    type: ClassVar[str] = "flow.stop"
    version: ClassVar[int] = 1
    category: ClassVar[BlockCategory] = BlockCategory.ACTION
    title: ClassVar[str] = "Завершить"
    description: ClassVar[str] = (
        "Останавливает запуск: «Успешно» или «С ошибкой» и свой текст в истории. "
        "Полезно в ветке «Нет»."
    )
    #: No outputs: nothing goes after «Завершить».
    ports: ClassVar[tuple[Port, ...]] = ()
    timeout: ClassVar[float] = 5.0
    Settings = StopSettings
    Output = StopOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"message"})

    async def run(self, settings: StopSettings, ctx: ExecutionContext) -> BlockResult[StopOutput]:
        """End the run.

        Raises:
            FatalError: «С ошибкой»: the run fails with the text.
        """
        if settings.status == "error":
            raise FatalError(settings.message.strip() or "Остановлено блоком «Завершить»")
        return BlockResult(StopOutput(message=settings.message), STOP_PORT)
