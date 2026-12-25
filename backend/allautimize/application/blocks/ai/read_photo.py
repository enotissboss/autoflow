"""Action ``ai.read_photo`` («ИИ: данные с фото»): typed fields from photos by an AI model.

A screenshot of a cash machine, of an exchange account, of a confirmation window: the model
reads the named fields, the block makes them numbers / texts / yes-no / lists of numbers and
says which kind of screen it is (TZ-controls, этап 2). An album is one request with all photos.
"""

import json
import re
from typing import Annotated, Any, ClassVar
from uuid import UUID

from pydantic import BeforeValidator, Field, field_validator

from allautimize.application.blocks.ai.ask import (
    AI_MODEL_WIDGET,
    OPENROUTER_CREDENTIAL,
    PHOTO_NEEDS_BOT,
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
    Port,
    choice_field,
    credential_field,
)
from allautimize.application.blocks.telegram.base import TELEGRAM_CREDENTIAL
from allautimize.application.blocks.values import parse_number
from allautimize.application.models.app.browser import is_screenshot
from allautimize.core.models.base import BaseModel
from allautimize.core.settings import settings as app_settings

__all__ = [
    "ReadPhoto",
    "ReadPhotoSettings",
    "ReadPhotoOutput",
    "PhotoField",
    "MAX_PHOTOS",
    "MAX_FIELDS",
    "parse_answer",
    "photo_ids",
]

#: int: Most photos in one request (an album of Telegram is up to 10).
MAX_PHOTOS = 10
#: int: Fields available as chips «Поле 1» … «Поле 10».
MAX_FIELDS = 10
#: int: Most kinds of screens to tell apart.
MAX_SCREEN_TYPES = 10
#: str: Port when every required field is read.
RECOGNIZED_PORT = "recognized"
#: str: Port when the model is not sure or a required field is empty.
NOT_RECOGNIZED_PORT = "not_recognized"
#: str: Screen type the model gives when the photo is none of the listed ones.
OTHER_SCREEN = "другое"
#: dict[str, str]: Kind of a field → title in the form.
_KINDS = {
    "number": "Число",
    "text": "Текст",
    "bool": "Да / нет",
    "numbers": "Список чисел",
}
#: dict[str, str]: Kind of a field → how the model writes it.
_KIND_HINTS = {
    "number": "число (точка — дробная часть, без пробелов и валюты)",
    "text": "строка",
    "bool": "true или false",
    "numbers": "массив чисел",
}
_SYSTEM = (
    "Ты читаешь данные с фото: скриншоты приложений, сайтов, табло, документов. "
    "Ответь ТОЛЬКО JSON-объектом без пояснений и без markdown. "
    "Не придумывай: если значения на фото нет или его не прочитать уверенно — null. "
    'Поле "confident" — true, только если все значения прочитаны уверенно.'
)
_RETRY_NOTE = "Предыдущий ответ был не JSON. Ответь строго одним JSON-объектом."
_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$")
#: re.Pattern: Anything but a number in a text like «139 804,36 USDT».
_NOT_NUMBER = re.compile(r"[^\d,.\-\s  ]")


def photo_ids(value: Any) -> list[str]:
    """Photos of a template: a ``file_id`` or a screenshot, a list of them, or the photos of
    a trigger (``{{ n1.photos }}`` — objects with ``file_id``).

    Raises:
        ValueError: Not a photo or a list of photos.
    """
    items = value if isinstance(value, list) else [value]
    found: list[str] = []
    for item in items:
        if isinstance(item, dict):
            item = item.get("file_id")
        if isinstance(item, str) and item.strip():
            found.append(item.strip())
        elif item not in (None, ""):
            raise ValueError("Ожидается фото: {{ n1.photo.file_id }} или {{ n1.photos }}")
    return found


def _photo_field(title: str, **kwargs: Any) -> Any:
    """Photos typed as a template: a text input on the site."""

    def extra(schema: dict[str, Any]) -> None:
        schema.pop("items", None)
        schema["type"] = "string"
        schema["x-template"] = True

    return Field(title=title, json_schema_extra=extra, **kwargs)


#: Settings field with photos: one ``file_id``, a list, or the photos of an album.
PhotosValue = Annotated[list[str], BeforeValidator(photo_ids)]


class PhotoField(BaseModel):
    """One field to read: its name, kind and whether it must be on the photo."""

    name: str = Field(min_length=1, max_length=60, title="Название", examples=["Сумма"])
    kind: str = choice_field("Тип", _KINDS, "number")
    required: bool = Field(default=True, title="Обязательное")
    hint: str = Field(
        default="",
        max_length=300,
        title="Подсказка (необязательно)",
        examples=["Сумма в поле «К отправке», без комиссии"],
    )

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        return value.strip()

    @field_validator("kind")
    @classmethod
    def _known(cls, value: str) -> str:
        if value not in _KINDS:
            raise ValueError("Выберите тип поля из списка")
        return value


class ReadPhotoSettings(BlockSettings):
    """Settings of ``ai.read_photo``."""

    credential_id: UUID = credential_field("Ключ OpenRouter")
    model: str = Field(
        default=app_settings.OPENROUTER.DEFAULT_MODEL,
        title="Модель",
        max_length=200,
        examples=["openai/gpt-4o-mini"],
        description="Модель с поддержкой изображений; для мелких цифр — посильнее",
        json_schema_extra={"x-widget": AI_MODEL_WIDGET},
    )
    photos: PhotosValue = _photo_field(
        "Фото (одно или альбом)",
        min_length=1,
        examples=["{{ n1.photos }}", "{{ n1.photo.file_id }}", "{{ n2.screenshot }}"],
        description="Фото скачивает бот этой автоматизации; альбом — одним запросом",
    )
    instruction: str = Field(
        default="",
        max_length=4000,
        title="Что на фото (необязательно)",
        examples=["Скриншот вывода с биржи: сумма, валюта и кошелёк получателя"],
    )
    fields: list[PhotoField] = Field(
        min_length=1, max_length=MAX_FIELDS, title="Какие поля прочитать"
    )
    screen_types: list[str] = Field(
        default_factory=list,
        max_length=MAX_SCREEN_TYPES,
        title="Типы скриншотов (необязательно)",
        examples=[["отправка", "принятие", "машинка"]],
        description="ИИ выберет один или «другое»",
    )

    @field_validator("model")
    @classmethod
    def _model_id(cls, value: str) -> str:
        value = value.strip()
        if not is_model_id(value):
            raise ValueError("Неверный id модели: ожидается вида openai/gpt-4o-mini")
        return value

    @field_validator("photos")
    @classmethod
    def _photos(cls, value: list[str]) -> list[str]:
        if len(value) > MAX_PHOTOS:
            raise ValueError(f"Не больше {MAX_PHOTOS} фото за раз")
        return value

    @field_validator("fields")
    @classmethod
    def _unique(cls, value: list[PhotoField]) -> list[PhotoField]:
        names = [f.name.casefold() for f in value]
        if len(set(names)) != len(names):
            raise ValueError("Названия полей повторяются")
        return value

    @field_validator("screen_types")
    @classmethod
    def _types(cls, value: list[str]) -> list[str]:
        return [v.strip() for v in value if v.strip()]


class ReadPhotoOutput(BlockOutput):
    """Output of ``ai.read_photo``: the fields in the order of the settings and by name."""

    field_1: Any = Field(default=None, title="Поле 1")
    field_2: Any = Field(default=None, title="Поле 2")
    field_3: Any = Field(default=None, title="Поле 3")
    field_4: Any = Field(default=None, title="Поле 4")
    field_5: Any = Field(default=None, title="Поле 5")
    field_6: Any = Field(default=None, title="Поле 6")
    field_7: Any = Field(default=None, title="Поле 7")
    field_8: Any = Field(default=None, title="Поле 8")
    field_9: Any = Field(default=None, title="Поле 9")
    field_10: Any = Field(default=None, title="Поле 10")
    values: dict[str, Any] = Field(default_factory=dict, title="Поля по названиям")
    screen_type: str = Field(default="", title="Тип скриншота")
    recognized: bool = Field(default=False, title="Распознано")
    missing: list[str] = Field(default_factory=list, title="Каких обязательных полей нет")
    raw: str = Field(default="", title="Ответ ИИ как есть")


def _prompt(settings: ReadPhotoSettings) -> str:
    """Request to the model: what is on the photos, the fields and their kinds."""
    lines = []
    if settings.instruction.strip():
        lines += [settings.instruction.strip(), ""]
    lines.append("Верни JSON с ключами:")
    for field in settings.fields:
        hint = f" — {field.hint.strip()}" if field.hint.strip() else ""
        lines.append(f'- "{field.name}": {_KIND_HINTS[field.kind]}{hint}')
    if settings.screen_types:
        options = ", ".join(f'"{t}"' for t in [*settings.screen_types, OTHER_SCREEN])
        lines.append(f'- "screen_type": одно из {options}')
    lines.append('- "confident": true или false')
    if len(settings.photos) > 1:
        lines.append(f"Фото {len(settings.photos)}: значения ищи на всех.")
    return "\n".join(lines)


def _number(value: Any) -> float | None:
    """A number of the answer: a JSON number or a text like «139 804,36 USDT»."""
    if isinstance(value, str):
        value = _NOT_NUMBER.sub("", value).strip()
    number = parse_number(value)
    if number is None:
        return None
    return float(number) if number != number.to_integral_value() else float(int(number))


def _typed(kind: str, value: Any) -> Any:
    """A value of the answer in the kind of its field; ``None`` — not read."""
    if value is None or value == "":
        return None
    if kind == "number":
        return _number(value)
    if kind == "bool":
        if isinstance(value, bool):
            return value
        text = str(value).strip().casefold()
        if text in {"true", "да", "yes", "1"}:
            return True
        if text in {"false", "нет", "no", "0"}:
            return False
        return None
    if kind == "numbers":
        items = value if isinstance(value, list) else [value]
        numbers = [n for n in (_number(item) for item in items) if n is not None]
        return numbers or None
    return str(value).strip() or None


def parse_answer(answer: str, settings: ReadPhotoSettings) -> ReadPhotoOutput:
    """Typed fields of the answer of the model.

    Raises:
        ValueError: The answer is not a JSON object.
    """
    data: Any = json.loads(_FENCE.sub("", answer.strip()))
    if not isinstance(data, dict):
        raise ValueError("not an object")
    lowered = {str(k).strip().casefold(): v for k, v in data.items()}
    values = {f.name: _typed(f.kind, lowered.get(f.name.casefold())) for f in settings.fields}
    missing = [f.name for f in settings.fields if f.required and values[f.name] is None]
    screen = str(lowered.get("screen_type") or "").strip()
    if settings.screen_types:
        known = {t.casefold(): t for t in settings.screen_types}
        screen = known.get(screen.casefold(), OTHER_SCREEN)
    confident = lowered.get("confident") is not False
    ordered = {f"field_{i + 1}": values[f.name] for i, f in enumerate(settings.fields)}
    return ReadPhotoOutput(
        values=values,
        screen_type=screen,
        recognized=confident and not missing,
        missing=missing,
        raw=answer[:4000],
        **ordered,
    )


class ReadPhoto(Block[ReadPhotoSettings, ReadPhotoOutput]):
    """Reads typed fields (sum, wallet, currency) and the kind of screen from photos."""

    type: ClassVar[str] = "ai.read_photo"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"model", "instruction", "screen_types"})
    category: ClassVar[BlockCategory] = BlockCategory.TRANSFORM
    title: ClassVar[str] = "ИИ: данные с фото"
    description: ClassVar[str] = (
        "Читает с фото или альбома названные поля — числа, текст, да/нет — и тип скриншота. "
        "Выходы «Распознано» и «Не распознано»."
    )
    credential_type: ClassVar[str | None] = OPENROUTER_CREDENTIAL
    ports: ClassVar[tuple[Port, ...]] = (
        Port(RECOGNIZED_PORT, "Распознано"),
        Port(NOT_RECOGNIZED_PORT, "Не распознано"),
    )
    timeout: ClassVar[float] = 180.0
    Settings = ReadPhotoSettings
    Output = ReadPhotoOutput
    # Numbers and texts read from photos are data of the run: only the decision stays.
    history_fields: ClassVar[frozenset[str]] = frozenset({"screen_type", "missing"})

    def schema_requirement(self, settings: dict[str, Any]) -> tuple[str, str] | None:
        """Photos of Telegram are downloaded by a bot of the automation: the schema needs one."""
        try:
            photos = photo_ids(settings.get("photos") or [])
        except ValueError:
            return None  # the form shows the error of the field
        if any(not is_screenshot(p) for p in photos):
            return TELEGRAM_CREDENTIAL, PHOTO_NEEDS_BOT
        return None

    async def run(
        self, settings: ReadPhotoSettings, ctx: ExecutionContext
    ) -> BlockResult[ReadPhotoOutput]:
        """Download the photos and ask the model once (again once if the answer is not JSON).

        Raises:
            FatalError: Key rejected, daily limit used up, no photo, the answer is not JSON.
            RetryableError: AI or Telegram unavailable.
        """
        images = [await ctx.photo(file_id) for file_id in settings.photos]
        ai = await ctx.ai(settings.credential_id)
        prompt = _prompt(settings)
        reply = await ai.ask(settings.model, _SYSTEM, prompt, images)
        try:
            output = parse_answer(reply.text, settings)
        except (ValueError, TypeError):
            reply = await ai.ask(settings.model, _SYSTEM, f"{prompt}\n\n{_RETRY_NOTE}", images)
            try:
                output = parse_answer(reply.text, settings)
            except (ValueError, TypeError) as error:
                raise FatalError("ИИ ответил не в том виде: попробуйте другую модель") from error
        port = RECOGNIZED_PORT if output.recognized else NOT_RECOGNIZED_PORT
        return BlockResult(output, port)
