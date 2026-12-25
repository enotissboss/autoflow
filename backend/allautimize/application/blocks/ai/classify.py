"""Action ``ai.classify`` («ИИ: выбрать вариант»): the model puts a text into one option."""

from typing import ClassVar
from uuid import UUID

from pydantic import Field, field_validator

from allautimize.application.blocks.ai.ask import (
    AI_MODEL_WIDGET,
    OPENROUTER_CREDENTIAL,
    is_model_id,
)
from allautimize.application.blocks.base import (
    Block,
    BlockCategory,
    BlockOutput,
    BlockResult,
    BlockSettings,
    ExecutionContext,
    Port,
    PortOptions,
    credential_field,
    template_field,
)
from allautimize.core.settings import settings as app_settings

__all__ = ["AiClassify", "AiClassifySettings", "OTHER_PORT", "MAX_OPTIONS", "pick_option"]

OTHER_PORT = "other"
MAX_OPTIONS = 10
_SYSTEM = (
    "Ты относишь текст к одному из вариантов. Ответь ТОЛЬКО названием одного варианта из списка, "
    "слово в слово, без пояснений. Если ни один не подходит — ответь «Другое»."
)


class AiClassifySettings(BlockSettings):
    """Settings of ``ai.classify``."""

    credential_id: UUID = credential_field("Ключ OpenRouter")
    model: str = Field(
        default=app_settings.OPENROUTER.DEFAULT_MODEL,
        title="Модель",
        max_length=200,
        json_schema_extra={"x-widget": AI_MODEL_WIDGET},
    )
    text: str = template_field("Какой текст разложить", min_length=1, examples=["{{ n1.text }}"])
    options: list[str] = Field(
        min_length=1,
        max_length=MAX_OPTIONS,
        title="Варианты (выход на каждый)",
        examples=[["Жалоба", "Вопрос", "Заказ"]],
    )
    hint: str = Field(default="", max_length=2000, title="Подсказка ИИ (необязательно)")

    @field_validator("model")
    @classmethod
    def _model_id(cls, value: str) -> str:
        value = value.strip()
        if not is_model_id(value):
            raise ValueError("Неверный id модели: ожидается вида openai/gpt-4o-mini")
        return value


class AiClassifyOutput(BlockOutput):
    """Output of ``ai.classify``."""

    choice: str = Field(default="", title="Выбранный вариант")
    answer: str = Field(default="", title="Ответ ИИ как есть")


def pick_option(answer: str, options: list[str]) -> int | None:
    """Index of the option the model named (case, quotes and a dot do not matter)."""
    cleaned = answer.strip().strip("«»\"'.").strip().casefold()
    for i, option in enumerate(options):
        if option.strip().casefold() == cleaned:
            return i
    for i, option in enumerate(options):  # «Это жалоба.» — the option inside a short answer
        if option.strip().casefold() in cleaned and len(cleaned) <= len(option) + 30:
            return i
    return None


class AiClassify(Block[AiClassifySettings, AiClassifyOutput]):
    """The AI chooses one of your options for a text; an output per option and «Другое»."""

    type: ClassVar[str] = "ai.classify"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"model", "hint"})
    category: ClassVar[BlockCategory] = BlockCategory.TRANSFORM
    title: ClassVar[str] = "ИИ: выбрать вариант"
    description: ClassVar[str] = (
        "ИИ относит текст к одному из ваших вариантов: выход на каждый и «Другое»."
    )
    credential_type: ClassVar[str | None] = OPENROUTER_CREDENTIAL
    timeout: ClassVar[float] = 120.0
    ports: ClassVar[tuple[Port, ...]] = (Port(OTHER_PORT, "Другое"),)
    port_options: ClassVar[PortOptions | None] = PortOptions(
        "options", "opt_", (Port(OTHER_PORT, "Другое"),), MAX_OPTIONS
    )
    Settings = AiClassifySettings
    Output = AiClassifyOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"choice"})

    async def run(
        self, settings: AiClassifySettings, ctx: ExecutionContext
    ) -> BlockResult[AiClassifyOutput]:
        """Ask the model and go by the output of its option.

        Raises:
            FatalError: Key rejected, daily limit used up.
            RetryableError: AI unavailable.
        """
        ai = await ctx.ai(settings.credential_id)
        listed = "\n".join(f"- {o}" for o in settings.options)
        hint = f"\n\nПодсказка: {settings.hint}" if settings.hint.strip() else ""
        prompt = f"Варианты:\n{listed}{hint}\n\nТекст:\n{settings.text}"
        reply = await ai.ask(settings.model, _SYSTEM, prompt, None)
        index = pick_option(reply.text, settings.options)
        if index is None:
            return BlockResult(AiClassifyOutput(answer=reply.text), OTHER_PORT)
        output = AiClassifyOutput(choice=settings.options[index], answer=reply.text)
        return BlockResult(output, f"opt_{index + 1}")
