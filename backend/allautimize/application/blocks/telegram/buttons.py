"""Buttons under messages of the bot (ТЗ «блоки редактора», этап Д).

* ``telegram.ask_buttons`` («Вопрос с кнопками»): sends a question with buttons and waits for a
  press; an output per button and «Время вышло». Callback data: ``w:<run+node tag>:<index>``.
* ``telegram.button_pressed`` («Нажата кнопка»): starts the automation when a button of
  «Отправить сообщение» (callback data ``b:<index>``) is pressed.
"""

import hashlib
from datetime import timedelta
from typing import Any, ClassVar

from pydantic import Field, ValidationError, field_validator

from allautimize.application.blocks.base import (
    TIMEOUT_PORT,
    BlockOutput,
    BlockResult,
    ExecutionContext,
    Port,
    PortOptions,
    TriggerBlock,
    TriggerEvent,
    TriggerKind,
    WaitBlock,
    WaitFor,
    template_field,
)
from allautimize.application.blocks.telegram.base import (
    TELEGRAM_BOT_CREDENTIAL,
    TelegramOnlyBotSettings,
    chat_field,
    person_field,
    target_chat,
    to_field,
)
from allautimize.application.blocks.telegram.message_received import TelegramUser
from allautimize.application.blocks.telegram.send_message import MAX_TEXT_LENGTH
from allautimize.application.blocks.telegram.wait_message import (
    remind_minutes_field,
    remind_text_field,
    remind_times_field,
    reminders,
    wait_minutes_field,
)

__all__ = [
    "AskButtons",
    "AskButtonsSettings",
    "ButtonPressed",
    "ButtonPressedSettings",
    "MAX_BUTTONS",
    "wait_callback",
    "send_callback",
    "question_callback",
    "question_prefix",
    "button_texts",
]

#: int: Most buttons under a message.
MAX_BUTTONS = 8
#: int: Longest button text.
MAX_BUTTON_TEXT = 60


def _wait_tag(wait_key: str) -> str:
    """Short tag of a run and node: callback data is at most 64 bytes."""
    return hashlib.sha1(wait_key.encode(), usedforsecurity=False).hexdigest()[:16]


def wait_callback(wait_key: str, index: int) -> str:
    """Callback data of a button of «Вопрос с кнопками»."""
    return f"w:{_wait_tag(wait_key)}:{index}"


def question_prefix(wait_key: str) -> str:
    """Start of the callback data of the buttons of «Вопросы с кнопками по списку»."""
    return f"w:{_wait_tag(wait_key)}:"


def question_callback(wait_key: str, question: int, button: int) -> str:
    """Callback data of a button of a question of «Вопросы с кнопками по списку»:
    ``w:<tag>:<question>:<button>`` (the press of one question is not taken by another).
    """
    return f"{question_prefix(wait_key)}{question}:{button}"


def send_callback(index: int) -> str:
    """Callback data of a button of «Отправить сообщение» (it starts «Нажата кнопка»)."""
    return f"b:{index}"


def button_texts(value: list[str]) -> list[str]:
    """Button texts without empty ones, cut to the Telegram limit.

    Raises:
        ValueError: No buttons.
    """
    texts = [v.strip()[:MAX_BUTTON_TEXT] for v in value if v.strip()]
    if not texts:
        raise ValueError("Добавьте хотя бы одну кнопку")
    return texts


class AskButtonsSettings(TelegramOnlyBotSettings):
    """Settings of ``telegram.ask_buttons``."""

    to: str = to_field()
    chat_id: str = chat_field("Куда отправить", ["{{ n1.message.chat.id }}"])
    person: str = person_field()
    text: str = template_field("Вопрос", min_length=1, max_length=MAX_TEXT_LENGTH)
    buttons: list[str] = Field(
        min_length=1,
        max_length=MAX_BUTTONS,
        title="Кнопки (выход на каждую)",
        examples=[["Да", "Нет"]],
    )
    timeout_minutes: int = wait_minutes_field()
    #: str: Filled by the engine (run and node), so the presses of this question are told apart.
    wait_key: str = Field(default="", json_schema_extra={"x-hidden": True})
    # Optional, so the version stays 1 (TZ-controls, этап 6).
    remind_times: int = remind_times_field()
    remind_minutes: int = remind_minutes_field()
    remind_text: str = remind_text_field("Пусто — вопрос ещё раз; кнопки — те же")

    @field_validator("buttons")
    @classmethod
    def _texts(cls, value: list[str]) -> list[str]:
        return button_texts(value)


class PressOutput(BlockOutput):
    """Who pressed which button."""

    pressed: bool = Field(default=False, title="Кнопку нажали")
    button: str = Field(default="", title="Текст кнопки")
    user: TelegramUser = Field(default_factory=lambda: TelegramUser(id=0), title="Кто нажал")
    message_id: int = Field(default=0, title="ID сообщения с кнопками")
    chat_id: int = Field(default=0, title="ID чата")


def _press(raw: dict[str, Any], button: str) -> PressOutput:
    message: Any = raw.get("message") or {}
    try:
        user = TelegramUser.model_validate(raw.get("from") or {"id": 0})
    except ValidationError:
        user = TelegramUser(id=0)
    chat: Any = message.get("chat") or {}
    return PressOutput(
        pressed=True,
        button=button,
        user=user,
        message_id=int(message.get("message_id") or 0),
        chat_id=int(chat.get("id") or 0),
    )


class AskButtons(WaitBlock[AskButtonsSettings, PressOutput]):
    """Sends a question with buttons and waits for a press: an output per button."""

    type: ClassVar[str] = "telegram.ask_buttons"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset(
        {
            "timeout_minutes",
            "remind_times",
            "remind_minutes",
            "remind_text",
        }
    )
    title: ClassVar[str] = "Вопрос с кнопками"
    description: ClassVar[str] = (
        "Отправляет вопрос с кнопками и ждёт нажатия (до 7 суток). "
        "Выход на каждую кнопку и «Время вышло»."
    )
    credential_type: ClassVar[str | None] = TELEGRAM_BOT_CREDENTIAL
    ports: ClassVar[tuple[Port, ...]] = (Port(TIMEOUT_PORT, "Время вышло"),)
    port_options: ClassVar[PortOptions | None] = PortOptions(
        "buttons", "btn_", (Port(TIMEOUT_PORT, "Время вышло"),), MAX_BUTTONS
    )
    wait_key_setting: ClassVar[str | None] = "wait_key"
    Settings = AskButtonsSettings
    Output = PressOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"button"})

    async def start(self, settings: AskButtonsSettings, ctx: ExecutionContext) -> None:
        """Send the question with the buttons (once, not when a paused run is picked up again)."""
        await self._ask(settings, ctx, settings.text)

    async def remind(self, settings: AskButtonsSettings, ctx: ExecutionContext) -> None:
        """Ask again (or the reminder text) with the same buttons: a press under any of the
        messages goes on with the run.
        """
        await self._ask(settings, ctx, settings.remind_text.strip() or settings.text)

    @staticmethod
    async def _ask(settings: AskButtonsSettings, ctx: ExecutionContext, text: str) -> None:
        """Send a message with the buttons of the question."""
        bot = await ctx.telegram(settings.credential_id)
        buttons = [
            (label, wait_callback(settings.wait_key, i)) for i, label in enumerate(settings.buttons)
        ]
        chat = await target_chat(bot, settings.to, settings.chat_id, settings.person, ctx)
        await bot.send_message(chat, text, None, buttons)

    async def wait_for(self, settings: AskButtonsSettings, ctx: ExecutionContext) -> WaitFor:
        """Wait for presses coming to the bot."""
        await ctx.telegram(settings.credential_id)  # FatalError if not the owner's bot
        return WaitFor(
            TriggerKind.TELEGRAM_CALLBACK,
            settings.credential_id,
            timedelta(minutes=settings.timeout_minutes),
            **reminders(settings.remind_times, settings.remind_minutes),
        )

    def on_event(
        self, settings: AskButtonsSettings, event: TriggerEvent
    ) -> BlockResult[PressOutput] | None:
        """A press of a button of this question (of this run and node)."""
        if event.kind != TriggerKind.TELEGRAM_CALLBACK:
            return None
        data = str(event.payload.get("data") or "")
        prefix = f"w:{_wait_tag(settings.wait_key)}:"
        index_text = data[len(prefix) :]
        if not data.startswith(prefix) or not index_text.isdigit():
            return None
        index = int(index_text)
        if index >= len(settings.buttons):
            return None
        return BlockResult(_press(event.payload, settings.buttons[index]), f"btn_{index + 1}")

    def on_timeout(self, settings: AskButtonsSettings) -> BlockResult[PressOutput]:
        """Nobody pressed in time."""
        return BlockResult(PressOutput(), TIMEOUT_PORT)


class ButtonPressedSettings(TelegramOnlyBotSettings):
    """Settings of ``telegram.button_pressed``."""

    chat_ids: list[int] = Field(default_factory=list, title="Чаты (пусто — все)")
    buttons: list[str] = Field(
        default_factory=list,
        max_length=20,
        title="Какие кнопки (пусто — любые)",
        examples=[["Принять"]],
    )


class ButtonPressed(TriggerBlock[ButtonPressedSettings, PressOutput]):
    """Starts the automation when a button under a message of the bot is pressed."""

    type: ClassVar[str] = "telegram.button_pressed"
    version: ClassVar[int] = 1
    title: ClassVar[str] = "Нажата кнопка"
    description: ClassVar[str] = (
        "Запускает автоматизацию по нажатию кнопки под сообщением бота "
        "(кнопки задаются в «Отправить сообщение»)."
    )
    credential_type: ClassVar[str | None] = TELEGRAM_BOT_CREDENTIAL
    trigger_kind: ClassVar[TriggerKind] = TriggerKind.TELEGRAM_CALLBACK
    Settings = ButtonPressedSettings
    Output = PressOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"button"})

    def matches(self, settings: ButtonPressedSettings, event: TriggerEvent) -> PressOutput | None:
        """A press of a button of «Отправить сообщение» (not of «Вопрос с кнопками»)."""
        if event.kind != TriggerKind.TELEGRAM_CALLBACK:
            return None
        raw = event.payload
        data = str(raw.get("data") or "")
        if not data.startswith("b:"):
            return None
        button = _button_text(raw, data)
        output = _press(raw, button)
        if settings.chat_ids and output.chat_id not in settings.chat_ids:
            return None
        wanted = {b.strip().casefold() for b in settings.buttons if b.strip()}
        if wanted and button.strip().casefold() not in wanted:
            return None
        return output


def _button_text(raw: dict[str, Any], data: str) -> str:
    """Text of the pressed button, from the keyboard of its message."""
    markup: Any = (raw.get("message") or {}).get("reply_markup") or {}
    for row in markup.get("inline_keyboard") or []:
        for button in row:
            if isinstance(button, dict) and button.get("callback_data") == data:
                return str(button.get("text") or "")
    return ""
