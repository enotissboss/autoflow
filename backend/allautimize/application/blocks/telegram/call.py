"""Action ``telegram.call`` («Позвонить в Telegram», TZ-aurora, этап 13): ring and hang up.

As Aurora wakes up the one on duty at a fire: the account calls the person, the phone rings until
they pick up or the time is out, and the call ends at once — there is no conversation and no sound.
Only an account calls (a bot cannot).
"""

from typing import ClassVar
from uuid import UUID

from pydantic import Field, field_validator

from allautimize.application.blocks.base import (
    BlockOutput,
    BlockResult,
    ExecutionContext,
    Port,
    RetryPolicy,
    TelegramClient,
    credential_field,
    template_field,
)
from allautimize.application.blocks.telegram.base import (
    TELEGRAM_USER_CREDENTIAL,
    TelegramActionBlock,
    TelegramBotSettings,
)

__all__ = ["Call", "CallSettings", "CallOutput", "ANSWERED_PORT", "NO_ANSWER_PORT"]

ANSWERED_PORT, NO_ANSWER_PORT = "answered", "no_answer"
MIN_RING, MAX_RING = 5, 60


class CallSettings(TelegramBotSettings):
    """Settings of ``telegram.call``."""

    credential_id: UUID = credential_field("Аккаунт Telegram")
    person: str = template_field(
        "Кому: @username или ID",
        min_length=1,
        examples=["@example_user", "{{ n2.values.Ответственный }}"],
    )
    ring_seconds: int = Field(
        default=30,
        ge=MIN_RING,
        le=MAX_RING,
        title="Сколько звонить, секунд",
        description="Взял трубку — звонок сразу завершается",
    )

    @field_validator("person")
    @classmethod
    def _person(cls, value: str) -> str:
        text = value.strip()
        if not text.startswith("@") and not text.lstrip("-").isdigit():
            raise ValueError("Укажите @username или ID человека")
        return text


class CallOutput(BlockOutput):
    """Output of ``telegram.call``."""

    answered: bool = Field(title="Взял трубку")
    person: str = Field(default="", title="Кому звонили")


class Call(TelegramActionBlock[CallSettings, CallOutput]):
    """Rings a person from the account and hangs up."""

    type: ClassVar[str] = "telegram.call"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"ring_seconds"})
    title: ClassVar[str] = "Позвонить в Telegram"
    description: ClassVar[str] = (
        "Аккаунт звонит человеку, чтобы он срочно посмотрел уведомление: телефон звонит, "
        "разговора нет. Выходы «Взял трубку» и «Не ответил»."
    )
    credential_type: ClassVar[str | None] = TELEGRAM_USER_CREDENTIAL
    ports: ClassVar[tuple[Port, ...]] = (
        Port(ANSWERED_PORT, "Взял трубку"),
        Port(NO_ANSWER_PORT, "Не ответил"),
    )
    timeout: ClassVar[float] = MAX_RING + 60.0
    # A repeat would ring the person a second time.
    retry: ClassVar[RetryPolicy] = RetryPolicy(max_attempts=1)
    Settings = CallSettings
    Output = CallOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"answered", "person"})

    async def call(
        self, bot: TelegramClient, settings: CallSettings, ctx: ExecutionContext
    ) -> BlockResult[CallOutput]:
        """Ring.

        Raises:
            FatalError: Not an account, no such person, calls forbidden, too many calls.
            RetryableError: Telegram is unavailable.
        """
        person: int | str = int(settings.person) if settings.person[0] != "@" else settings.person
        answered = await bot.ring(person, settings.ring_seconds)
        output = CallOutput(answered=answered, person=settings.person)
        return BlockResult(output, ANSWERED_PORT if answered else NO_ANSWER_PORT)
