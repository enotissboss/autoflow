"""Action ``ai.extract`` («ИИ: достать данные»): named fields from a free text by an AI model."""

import json
import re
from typing import Any, ClassVar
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
    FatalError,
    credential_field,
    template_field,
)
from allautimize.core.settings import settings as app_settings

__all__ = ["AiExtract", "AiExtractSettings", "AiExtractOutput", "MAX_FIELDS", "parse_fields"]

#: int: Fields available as chips «Поле 1» … «Поле 5».
MAX_FIELDS = 5
_SYSTEM = (
    "Ты извлекаешь данные из текста. Ответь ТОЛЬКО JSON-объектом без пояснений: "
    "ключи — ровно названия полей из запроса, значения — строки из текста. "
    "Если поля в тексте нет — пустая строка."
)
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")


class AiExtractSettings(BlockSettings):
    """Settings of ``ai.extract``."""

    credential_id: UUID = credential_field("Ключ OpenRouter")
    model: str = Field(
        default=app_settings.OPENROUTER.DEFAULT_MODEL,
        title="Модель",
        max_length=200,
        json_schema_extra={"x-widget": AI_MODEL_WIDGET},
    )
    text: str = template_field("Из какого текста", min_length=1, examples=["{{ n1.text }}"])
    fields: list[str] = Field(
        min_length=1,
        max_length=MAX_FIELDS,
        title="Какие поля достать",
        examples=[["Имя", "Телефон", "Сумма"]],
    )

    @field_validator("model")
    @classmethod
    def _model_id(cls, value: str) -> str:
        value = value.strip()
        if not is_model_id(value):
            raise ValueError("Неверный id модели: ожидается вида openai/gpt-4o-mini")
        return value

    @field_validator("fields")
    @classmethod
    def _names(cls, value: list[str]) -> list[str]:
        names = [v.strip() for v in value if v.strip()]
        if not names:
            raise ValueError("Укажите хотя бы одно поле")
        return names


class AiExtractOutput(BlockOutput):
    """Output of ``ai.extract``: the fields in the order of the settings and by name."""

    field_1: str = Field(default="", title="Поле 1")
    field_2: str = Field(default="", title="Поле 2")
    field_3: str = Field(default="", title="Поле 3")
    field_4: str = Field(default="", title="Поле 4")
    field_5: str = Field(default="", title="Поле 5")
    values: dict[str, str] = Field(default_factory=dict, title="Поля по названиям")
    found: bool = Field(default=False, title="Хоть одно поле найдено")


def parse_fields(answer: str, names: list[str]) -> dict[str, str]:
    """Values of the named fields from the answer of the model (JSON, maybe in a code block).

    Raises:
        FatalError: The answer is not a JSON object.
    """
    try:
        data: Any = json.loads(_FENCE.sub("", answer.strip()))
    except json.JSONDecodeError as error:
        raise FatalError("ИИ ответил не в том виде: попробуйте другую модель") from error
    if not isinstance(data, dict):
        raise FatalError("ИИ ответил не в том виде: попробуйте другую модель")
    lowered = {str(k).strip().casefold(): v for k, v in data.items()}
    return {name: str(lowered.get(name.casefold()) or "").strip() for name in names}


class AiExtract(Block[AiExtractSettings, AiExtractOutput]):
    """Pulls named fields (name, phone, sum) out of a free text."""

    type: ClassVar[str] = "ai.extract"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"model"})
    category: ClassVar[BlockCategory] = BlockCategory.TRANSFORM
    title: ClassVar[str] = "ИИ: достать данные"
    description: ClassVar[str] = (
        "Из свободного текста достаёт названные поля (имя, телефон, сумму); "
        "каждое — отдельным чипом."
    )
    credential_type: ClassVar[str | None] = OPENROUTER_CREDENTIAL
    timeout: ClassVar[float] = 120.0
    Settings = AiExtractSettings
    Output = AiExtractOutput

    async def run(
        self, settings: AiExtractSettings, ctx: ExecutionContext
    ) -> BlockResult[AiExtractOutput]:
        """Ask the model for a JSON object with the fields.

        Raises:
            FatalError: Key rejected, daily limit used up, the answer is not JSON.
            RetryableError: AI unavailable.
        """
        ai = await ctx.ai(settings.credential_id)
        prompt = f"Поля: {', '.join(settings.fields)}\n\nТекст:\n{settings.text}"
        reply = await ai.ask(settings.model, _SYSTEM, prompt, None)
        values = parse_fields(reply.text, settings.fields)
        ordered = {f"field_{i + 1}": values[name] for i, name in enumerate(settings.fields)}
        return BlockResult(AiExtractOutput(values=values, found=any(values.values()), **ordered))
