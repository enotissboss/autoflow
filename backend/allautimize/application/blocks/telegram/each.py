"""Telegram blocks for every element of a list (TZ-controls, этап 5) instead of a loop in the graph.

* ``telegram.send_each`` («Сообщения по списку»): a message for every element; an element whose
  message failed does not stop the others.
* ``telegram.ask_each`` («Вопросы с кнопками по списку»): a question with buttons for every
  element (a payment «Да / Нет»); the answers are collected in the wait, the node goes on when
  all answered or the time is out.

``{{ item.… }}`` and ``{{ index }}`` in the text, chat, person and topic are the element and its
number.
"""

import asyncio
from datetime import timedelta
from time import monotonic
from typing import Any, ClassVar

from pydantic import Field, ValidationError, field_validator

from allautimize.application.blocks.base import (
    TIMEOUT_PORT,
    BlockOutput,
    BlockResult,
    ExecutionContext,
    FatalError,
    Port,
    RetryableError,
    RetryPolicy,
    TelegramClient,
    TriggerEvent,
    TriggerKind,
    WaitBlock,
    WaitFor,
    choice_field,
    template_field,
)
from allautimize.application.blocks.telegram.base import (
    TELEGRAM_BOT_CREDENTIAL,
    TelegramActionBlock,
    TelegramBotSettings,
    TelegramOnlyBotSettings,
    chat_field,
    person_field,
    target_chat,
    to_field,
)
from allautimize.application.blocks.telegram.buttons import (
    MAX_BUTTONS,
    button_texts,
    question_callback,
    question_prefix,
)
from allautimize.application.blocks.telegram.message_received import TelegramUser
from allautimize.application.blocks.telegram.send_message import MAX_TEXT_LENGTH, thread_of
from allautimize.application.blocks.telegram.wait_message import wait_minutes_field
from allautimize.application.blocks.values import (
    ListValue,
    as_text,
    list_template_field,
    render_items,
)
from allautimize.application.models.app.graph import DEFAULT_PORT

__all__ = [
    "SendEach",
    "SendEachSettings",
    "SendEachOutput",
    "AskEach",
    "AskEachSettings",
    "AskEachOutput",
    "MAX_MESSAGES",
    "MAX_QUESTIONS",
    "DONE_PORT",
]

#: int: Most messages of one «Сообщения по списку».
MAX_MESSAGES = 100
#: int: Most questions of one «Вопросы с кнопками по списку».
MAX_QUESTIONS = 50
#: str: Port of «Сообщения по списку» when a message was not sent.
ERROR_PORT = "error"
#: str: Port of «Вопросы с кнопками по списку» when every question is answered.
DONE_PORT = "done"
#: float: Time of «Сообщения по списку»; the elements left after it are «не успели».
BUDGET = 540.0
#: float: Longest pause Telegram may ask for (429) that the block waits out once.
MAX_RETRY_AFTER = 60.0
#: frozenset[str]: Settings with ``{{ item.… }}`` of the element.
ITEM_FIELDS = frozenset({"chat_id", "person", "text", "thread_id"})
_ON_ERROR = {
    "port": "Остальные — дальше, выход «Есть ошибки»",
    "fail": "Остановить запуск с ошибкой",
}


def _items_field() -> Any:
    return list_template_field(
        "Список",
        examples=["{{ n2.rows }}"],
        description="На каждый элемент: {{ item.поле }} — элемент, {{ index }} — номер",
    )


def _text_field(title: str) -> Any:
    return template_field(
        title,
        min_length=1,
        max_length=MAX_TEXT_LENGTH,
        examples=["{{ index }}. {{ item.name }}: {{ item.amount }}"],
    )


def _pause_field(default: int) -> Any:
    return Field(
        default=default,
        ge=0,
        le=10_000,
        title="Пауза между сообщениями, мс",
        description="В группу Telegram пускает около 20 сообщений в минуту",
    )


class _Element:
    """Texts of the settings for one element of the list."""

    def __init__(self, settings: Any, item: Any, index: int) -> None:
        """Substitute ``{{ item.… }}`` / ``{{ index }}`` of the element.

        Raises:
            FatalError: The element has no field of a template; the text is too long.
        """
        data = {"item": item, "index": index}
        texts = {name: as_text(render_items(getattr(settings, name), data)) for name in ITEM_FIELDS}
        self.chat_id, self.person = texts["chat_id"], texts["person"]
        self.text, self.thread_id = texts["text"], texts["thread_id"]
        if not self.text.strip():
            raise FatalError("Пустой текст")
        if len(self.text) > MAX_TEXT_LENGTH:
            raise FatalError(f"Текст длиннее {MAX_TEXT_LENGTH} символов")

    async def send(
        self,
        bot: TelegramClient,
        to: str,
        ctx: ExecutionContext,
        buttons: list[tuple[str, str]] | None = None,
    ) -> int:
        """Send the message of the element; once more after a short «Too Many Requests».

        Raises:
            FatalError: No chat or person; Telegram rejected the message.
            RetryableError: Telegram is unavailable twice.
        """
        chat = await target_chat(bot, to, self.chat_id, self.person, ctx)
        thread = thread_of(self.thread_id)
        # Without a topic the call stays as in «Отправить сообщение» (the doubles in tests too).
        extra = {"thread_id": thread} if thread is not None else {}
        try:
            return await bot.send_message(chat, self.text, None, buttons, **extra)
        except RetryableError as error:
            if (error.retry_after or 1.0) > MAX_RETRY_AFTER:
                raise
            await asyncio.sleep(error.retry_after or 1.0)
            return await bot.send_message(chat, self.text, None, buttons, **extra)


class SendEachSettings(TelegramBotSettings):
    """Settings of ``telegram.send_each``."""

    items: ListValue = _items_field()
    to: str = to_field()
    chat_id: str = chat_field("ID чата", ["{{ item.chat_id }}", "{{ n1.message.chat.id }}"])
    person: str = person_field()
    text: str = _text_field("Текст сообщения")
    thread_id: str = template_field(
        "Топик (ID, пусто — общий чат)", default="", examples=["{{ n1.message.thread_id }}"]
    )
    on_error: str = choice_field("Если сообщение не ушло", _ON_ERROR, "port")
    pause_ms: int = _pause_field(1000)


class SentItem(BlockOutput):
    """The message of one element."""

    index: int = Field(title="Номер элемента (с 1)")
    ok: bool = Field(title="Отправлено")
    message_id: int = Field(default=0, title="ID сообщения")
    error: str = Field(default="", title="Ошибка")


class SendEachOutput(BlockOutput):
    """Output of ``telegram.send_each``."""

    results: list[SentItem] = Field(title="По элементам")
    sent_count: int = Field(title="Отправлено")
    failed_count: int = Field(title="Не отправлено")
    total: int = Field(title="Элементов")


class SendEach(TelegramActionBlock[SendEachSettings, SendEachOutput]):
    """Sends a message for every element of a list."""

    type: ClassVar[str] = "telegram.send_each"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"thread_id", "on_error", "pause_ms"})
    title: ClassVar[str] = "Сообщения по списку"
    description: ClassVar[str] = (
        "Сообщение на каждый элемент списка (до 100): каждому сотруднику, в чат каждой строки. "
        "От бота или аккаунта."
    )
    ports: ClassVar[tuple[Port, ...]] = (
        Port(DEFAULT_PORT, "Все отправлены"),
        Port(ERROR_PORT, "Есть ошибки"),
    )
    timeout: ClassVar[float] = 600.0
    # A repeat of the block would send the messages of the elements done again.
    retry: ClassVar[RetryPolicy] = RetryPolicy(max_attempts=1)
    item_template_fields: ClassVar[frozenset[str]] = ITEM_FIELDS
    Settings = SendEachSettings
    Output = SendEachOutput
    history_fields: ClassVar[frozenset[str]] = frozenset(
        {"results[].index", "results[].ok", "results[].message_id", "results[].error"}
    )

    async def call(
        self, bot: TelegramClient, settings: SendEachSettings, ctx: ExecutionContext
    ) -> BlockResult[SendEachOutput]:
        """Send the messages one by one.

        Raises:
            FatalError: The list is too long; with «Остановить запуск» — the first message
                not sent (the text names the element).
        """
        if len(settings.items) > MAX_MESSAGES:
            raise FatalError(f"Слишком длинный список: {len(settings.items)} > {MAX_MESSAGES}")
        started = monotonic()
        results: list[SentItem] = []
        for index, item in enumerate(settings.items, start=1):
            if monotonic() - started > BUDGET:
                result = SentItem(index=index, ok=False, error="Не успели: вышло время блока")
            else:
                if index > 1 and settings.pause_ms:
                    await asyncio.sleep(settings.pause_ms / 1000)
                try:
                    message_id = await _Element(settings, item, index).send(bot, settings.to, ctx)
                    result = SentItem(index=index, ok=True, message_id=message_id)
                except (FatalError, RetryableError) as error:
                    result = SentItem(index=index, ok=False, error=error.message)
            if not result.ok and settings.on_error == "fail":
                raise FatalError(f"Элемент {index}: {result.error}")
            results.append(result)
        sent = sum(1 for r in results if r.ok)
        output = SendEachOutput(
            results=results, sent_count=sent, failed_count=len(results) - sent, total=len(results)
        )
        return BlockResult(output, DEFAULT_PORT if sent == len(results) else ERROR_PORT)


class AskEachSettings(TelegramOnlyBotSettings):
    """Settings of ``telegram.ask_each``."""

    items: ListValue = _items_field()
    to: str = to_field()
    chat_id: str = chat_field("Куда отправить", ["{{ n1.message.chat.id }}"])
    person: str = person_field()
    text: str = _text_field("Вопрос")
    thread_id: str = template_field(
        "Топик (ID, пусто — общий чат)", default="", examples=["{{ n1.message.thread_id }}"]
    )
    buttons: list[str] = Field(
        min_length=1, max_length=MAX_BUTTONS, title="Кнопки", examples=[["Да", "Нет"]]
    )
    timeout_minutes: int = wait_minutes_field()
    pause_ms: int = _pause_field(1000)
    #: str: Filled by the engine (run and node), so the presses of these questions are told apart.
    wait_key: str = Field(default="", json_schema_extra={"x-hidden": True})

    @field_validator("buttons")
    @classmethod
    def _texts(cls, value: list[str]) -> list[str]:
        return button_texts(value)


class AnswerItem(BlockOutput):
    """The answer to the question of one element."""

    index: int = Field(title="Номер элемента (с 1)")
    # Any: the element of the list as it came ({{ item.… }} of the next blocks).
    item: Any = Field(default=None, title="Элемент")
    answered: bool = Field(title="Ответили")
    button: str = Field(default="", title="Текст кнопки")
    button_number: int = Field(default=0, title="Номер кнопки (с 1, 0 — нет ответа)")
    user: TelegramUser = Field(default_factory=lambda: TelegramUser(id=0), title="Кто нажал")


class AskEachOutput(BlockOutput):
    """Output of ``telegram.ask_each``."""

    answers: list[AnswerItem] = Field(
        title="Ответы по элементам", description="{{ nX.answers.0.button }}"
    )
    answered_count: int = Field(title="Ответили")
    total: int = Field(title="Вопросов")


class AskEach(WaitBlock[AskEachSettings, AskEachOutput]):
    """Sends a question with buttons for every element and collects the answers."""

    type: ClassVar[str] = "telegram.ask_each"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset(
        {
            "thread_id",
            "timeout_minutes",
            "pause_ms",
        }
    )
    title: ClassVar[str] = "Вопросы с кнопками по списку"
    description: ClassVar[str] = (
        "Вопрос с кнопками на каждый элемент списка (до 50): подтвердить каждую оплату. "
        "Дальше — когда ответили на все или вышло время."
    )
    credential_type: ClassVar[str | None] = TELEGRAM_BOT_CREDENTIAL
    ports: ClassVar[tuple[Port, ...]] = (
        Port(DONE_PORT, "Ответили на все"),
        Port(TIMEOUT_PORT, "Время вышло"),
    )
    wait_key_setting: ClassVar[str | None] = "wait_key"
    collects_answers: ClassVar[bool] = True
    item_template_fields: ClassVar[frozenset[str]] = ITEM_FIELDS
    Settings = AskEachSettings
    Output = AskEachOutput
    history_fields: ClassVar[frozenset[str]] = frozenset(
        {"answers[].index", "answers[].answered", "answers[].button", "answers[].button_number"}
    )

    async def start(self, settings: AskEachSettings, ctx: ExecutionContext) -> None:
        """Send the questions (once, not when a paused run is picked up again).

        Raises:
            FatalError: The list is empty or too long; a question was not sent (the text names
                it; the questions sent before it stay in the chat).
            RetryableError: Telegram is unavailable.
        """
        if not settings.items:
            raise FatalError("Список пуст — спрашивать не о чем. Проверьте его условием до блока")
        if len(settings.items) > MAX_QUESTIONS:
            raise FatalError(f"Слишком длинный список: {len(settings.items)} > {MAX_QUESTIONS}")
        bot = await ctx.telegram(settings.credential_id)
        for index, item in enumerate(settings.items, start=1):
            if index > 1 and settings.pause_ms:
                await asyncio.sleep(settings.pause_ms / 1000)
            buttons = [
                (text, question_callback(settings.wait_key, index, number))
                for number, text in enumerate(settings.buttons)
            ]
            try:
                await _Element(settings, item, index).send(bot, settings.to, ctx, buttons)
            except FatalError as error:
                raise FatalError(f"Вопрос {index}: {error.message}") from error

    async def wait_for(self, settings: AskEachSettings, ctx: ExecutionContext) -> WaitFor:
        """Wait for presses coming to the bot."""
        await ctx.telegram(settings.credential_id)  # FatalError if not the owner's bot
        return WaitFor(
            TriggerKind.TELEGRAM_CALLBACK,
            settings.credential_id,
            timedelta(minutes=settings.timeout_minutes),
        )

    def on_event(
        self, settings: AskEachSettings, event: TriggerEvent
    ) -> BlockResult[AskEachOutput] | None:
        """One press does not end the wait: :meth:`on_answer` collects them."""
        return None

    def on_answer(self, settings: AskEachSettings, event: TriggerEvent) -> tuple[str, Any] | None:
        """A press of a button of a question of this run and node: (question, answer)."""
        if event.kind != TriggerKind.TELEGRAM_CALLBACK:
            return None
        data = str(event.payload.get("data") or "")
        prefix = question_prefix(settings.wait_key)
        question, _, button = data[len(prefix) :].partition(":")
        if not data.startswith(prefix) or not question.isdigit() or not button.isdigit():
            return None
        if not 1 <= int(question) <= len(settings.items) or int(button) >= len(settings.buttons):
            return None
        try:
            user = TelegramUser.model_validate(event.payload.get("from") or {"id": 0})
        except ValidationError:
            user = TelegramUser(id=0)
        return question, {"button": int(button), "user": user.model_dump(mode="json")}

    def on_answers(
        self, settings: AskEachSettings, answers: dict[str, Any], timed_out: bool
    ) -> BlockResult[AskEachOutput] | None:
        """All answered — «Ответили на все»; the time is out — «Время вышло» with what is there."""
        done = all(str(i) in answers for i in range(1, len(settings.items) + 1))
        if not done and not timed_out:
            return None
        return self._result(settings, answers, done)

    def on_timeout(self, settings: AskEachSettings) -> BlockResult[AskEachOutput]:
        """Nobody answered in time (the resolver passes the answers to :meth:`on_answers`)."""
        return self._result(settings, {}, done=False)

    @staticmethod
    def _result(
        settings: AskEachSettings, answers: dict[str, Any], done: bool
    ) -> BlockResult[AskEachOutput]:
        """Answers by elements; the port — all answered or the time is out."""
        items: list[AnswerItem] = []
        for index, item in enumerate(settings.items, start=1):
            answer = answers.get(str(index))
            if not isinstance(answer, dict):
                items.append(AnswerItem(index=index, item=item, answered=False))
                continue
            number = int(answer.get("button", 0))
            try:
                user = TelegramUser.model_validate(answer.get("user") or {"id": 0})
            except ValidationError:
                user = TelegramUser(id=0)
            items.append(
                AnswerItem(
                    index=index,
                    item=item,
                    answered=True,
                    button=settings.buttons[number] if number < len(settings.buttons) else "",
                    button_number=number + 1,
                    user=user,
                )
            )
        output = AskEachOutput(
            answers=items,
            answered_count=sum(1 for a in items if a.answered),
            total=len(items),
        )
        return BlockResult(output, DONE_PORT if done else TIMEOUT_PORT)
