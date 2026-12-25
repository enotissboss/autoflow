"""Action ``telegram.chat_members`` («Участники чата»): who is in a group (TZ-aurora, этап 6).

Only a Telegram account lists members (a bot sees only the administrators). The list is compared
with who sent a report: «Сравнить списки» of ``usernames`` and the authors of the period.
"""

from typing import ClassVar
from uuid import UUID

from pydantic import Field

from allautimize.application.blocks.base import (
    BlockOutput,
    BlockResult,
    ExecutionContext,
    TelegramClient,
    credential_field,
    template_field,
)
from allautimize.application.blocks.telegram.base import (
    TELEGRAM_USER_CREDENTIAL,
    TelegramActionBlock,
    TelegramBotSettings,
    chat_ref,
)
from allautimize.application.blocks.telegram.message_received import TelegramUser

__all__ = ["ChatMembers", "ChatMembersSettings", "ChatMembersOutput", "MAX_MEMBERS"]

#: int: Most members read at once.
MAX_MEMBERS = 10_000


class ChatMembersSettings(TelegramBotSettings):
    """Settings of ``telegram.chat_members``."""

    credential_id: UUID = credential_field("Аккаунт Telegram")
    chat: str = template_field(
        "Чат",
        min_length=1,
        examples=["Арбитражная команда", "-1001234567890", "@group"],
        description="ID, @username или точное название группы, где состоит аккаунт",
    )
    with_bots: bool = Field(default=False, title="Вместе с ботами")
    limit: int = Field(default=1000, ge=1, le=MAX_MEMBERS, title="Не больше участников")


class ChatMembersOutput(BlockOutput):
    """Output of ``telegram.chat_members``."""

    members: list[TelegramUser] = Field(default_factory=list, title="Участники")
    usernames: list[str] = Field(
        default_factory=list,
        title="Участники (@username)",
        description="У кого нет @username — нет в списке",
    )
    ids: list[int] = Field(default_factory=list, title="ID участников")
    count: int = Field(default=0, title="Сколько участников")


class ChatMembers(TelegramActionBlock[ChatMembersSettings, ChatMembersOutput]):
    """Lists the members of a group (an account only)."""

    type: ClassVar[str] = "telegram.chat_members"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"limit"})
    title: ClassVar[str] = "Участники чата"
    description: ClassVar[str] = (
        "Список участников группы — например, чтобы узнать, кто из них не прислал отчёт. "
        "Только аккаунт Telegram: бот видит лишь администраторов."
    )
    credential_type: ClassVar[str | None] = TELEGRAM_USER_CREDENTIAL
    timeout: ClassVar[float] = 120.0
    Settings = ChatMembersSettings
    Output = ChatMembersOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"count"})

    async def call(
        self, bot: TelegramClient, settings: ChatMembersSettings, ctx: ExecutionContext
    ) -> BlockResult[ChatMembersOutput]:
        """Read the members.

        Raises:
            FatalError: Not an account, no such chat, or the group hides its members.
            RetryableError: Telegram is unavailable.
        """
        chat = chat_ref(settings.chat)
        raw = await bot.chat_members(chat, settings.limit)
        people = [m for m in raw if settings.with_bots or not m.get("is_bot")]
        members = [TelegramUser.model_validate(m) for m in people]
        output = ChatMembersOutput(
            members=members,
            usernames=[f"@{m.username}" for m in members if m.username],
            ids=[m.id for m in members],
            count=len(members),
        )
        return BlockResult(output)
