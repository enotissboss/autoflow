"""Action ``ai.ask``: ask an AI model of OpenRouter, optionally about a photo."""

import re
from typing import Any, ClassVar
from uuid import UUID

from pydantic import Field, field_validator

from allautimize.application.blocks.base import (
    Block,
    BlockCategory,
    BlockOutput,
    BlockResult,
    BlockSettings,
    ExecutionContext,
    credential_field,
    template_field,
)
from allautimize.application.blocks.telegram.base import TELEGRAM_CREDENTIAL
from allautimize.application.models.app.browser import is_screenshot
from allautimize.core.settings import settings

__all__ = [
    "AskAi",
    "AskAiSettings",
    "AskAiOutput",
    "OPENROUTER_CREDENTIAL",
    "AI_MODEL_WIDGET",
    "is_model_id",
]

#: str: Type of the credential with an OpenRouter API key of the user.
OPENROUTER_CREDENTIAL = "openrouter"

#: str: Problem of a schema with a photo for the AI but without a Telegram bot.
PHOTO_NEEDS_BOT = (
    "Чтобы отправить фото ИИ, в схеме нужен Telegram-бот: триггер «Сообщение в Telegram» "
    "или «Ждать сообщение»"
)
#: int: Longest request, characters.
MAX_PROMPT = 8000
#: str: ``x-widget`` of the model field: a searchable list of OpenRouter models (GET /ai/models).
AI_MODEL_WIDGET = "ai-model"
#: re.Pattern: Model id of OpenRouter: ``vendor/model``, optionally ``:variant`` (``:free``)
#: and a leading ``~`` of aliases.
_MODEL_ID = re.compile(r"^~?[A-Za-z0-9][A-Za-z0-9._-]*/[A-Za-z0-9][A-Za-z0-9._:-]*$")


def is_model_id(value: str) -> bool:
    """The value looks like a model id of OpenRouter (``openai/gpt-4o-mini``)."""
    return len(value) <= 200 and _MODEL_ID.match(value) is not None


class AskAiSettings(BlockSettings):
    """Settings of ``ai.ask``."""

    credential_id: UUID = credential_field("Ключ OpenRouter")
    model: str = Field(
        default=settings.OPENROUTER.DEFAULT_MODEL,
        title="Модель",
        max_length=200,
        examples=["openai/gpt-4o-mini"],
        description="Любая модель OpenRouter; для фото — с поддержкой изображений",
        json_schema_extra={"x-widget": AI_MODEL_WIDGET},
    )
    system: str = Field(
        default="",
        max_length=4000,
        title="Инструкция (роль и стиль ответа)",
        examples=["Отвечай кратко, по-русски."],
    )
    prompt: str = template_field(
        "Запрос",
        min_length=1,
        max_length=MAX_PROMPT,
        examples=["Опиши, что на фото: {{ n1.text }}"],
    )
    photo_file_id: str = template_field(
        "Фото (file_id или скриншот, пусто — без фото)",
        default="",
        examples=["{{ n1.photo.file_id }}", "{{ n2.screenshot }}"],
        description="Фото скачивает бот этой автоматизации (триггера или «Ждать сообщение»)",
    )

    @field_validator("model")
    @classmethod
    def _model_id(cls, value: str) -> str:
        """Any model of OpenRouter: only the format of the id is checked."""
        value = value.strip()
        if not is_model_id(value):
            raise ValueError("Неверный id модели: ожидается вида openai/gpt-4o-mini")
        return value


class AskAiOutput(BlockOutput):
    """Output of ``ai.ask``."""

    text: str = Field(title="Ответ ИИ")
    model: str = Field(default="", title="Модель")
    tokens: int = Field(default=0, title="Потрачено токенов")
    cost: float | None = Field(default=None, title="Стоимость, $")


class AskAi(Block[AskAiSettings, AskAiOutput]):
    """Asks an AI model: answer a question, describe a photo, sort a message."""

    type: ClassVar[str] = "ai.ask"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"model", "system", "photo_file_id"})
    category: ClassVar[BlockCategory] = BlockCategory.TRANSFORM
    title: ClassVar[str] = "Запрос к ИИ"
    description: ClassVar[str] = (
        "Отправляет запрос (и, если нужно, фото из Telegram) модели ИИ и возвращает ответ текстом."
    )
    credential_type: ClassVar[str | None] = OPENROUTER_CREDENTIAL
    timeout: ClassVar[float] = 120.0
    Settings = AskAiSettings
    Output = AskAiOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"model"})

    def schema_requirement(self, settings: dict[str, Any]) -> tuple[str, str] | None:
        """A photo is downloaded by a bot of the automation: the schema needs one.

        A screenshot of «Действия на сайте» is not a file of a bot: no bot is needed for it.
        """
        photo = str(settings.get("photo_file_id") or "").strip()
        if photo and not is_screenshot(photo):
            return TELEGRAM_CREDENTIAL, PHOTO_NEEDS_BOT
        return None

    async def run(self, settings: AskAiSettings, ctx: ExecutionContext) -> BlockResult[AskAiOutput]:
        """Download the photo (if any) and ask the model.

        Raises:
            FatalError: Key rejected, daily limit used up, no photo, request rejected.
            RetryableError: AI or Telegram unavailable.
        """
        file_id = settings.photo_file_id.strip()
        image = await ctx.photo(file_id) if file_id else None
        ai = await ctx.ai(settings.credential_id)
        reply = await ai.ask(settings.model, settings.system, settings.prompt, image)
        return BlockResult(
            AskAiOutput(text=reply.text, model=reply.model, tokens=reply.tokens, cost=reply.cost)
        )
