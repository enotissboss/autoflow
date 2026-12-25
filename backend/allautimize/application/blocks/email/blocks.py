"""Mail: action ``email.send`` («Отправить письмо») and trigger ``email.received`` («Новое письмо»).

The letters of a trigger are read by the mail listener of the executor (IMAP, once a minute);
the filters of the trigger live here (:meth:`EmailReceived.matches`).
"""

import re
from typing import ClassVar
from uuid import UUID

from pydantic import Field, field_validator

from allautimize.application.blocks.base import (
    Block,
    BlockCategory,
    BlockOutput,
    BlockResult,
    BlockSettings,
    ExecutionContext,
    FatalError,
    OutgoingMail,
    TriggerBlock,
    TriggerEvent,
    TriggerKind,
    choice_field,
    credential_field,
    template_field,
)
from allautimize.application.blocks.credential_kinds import EMAIL_CREDENTIAL

__all__ = [
    "SendEmail",
    "SendEmailSettings",
    "SendEmailOutput",
    "EmailReceived",
    "EmailReceivedSettings",
    "EmailReceivedOutput",
    "addresses",
]

#: re.Pattern: One address.
_ADDRESS = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+$")
#: int: Addresses in «Кому».
MAX_TO = 10
#: int: Files attached.
MAX_FILES = 5
#: int: Size of all attachments, bytes.
MAX_ATTACHMENTS = 20 * 1024 * 1024
_FORMATS = {"text": "Простой текст", "html": "HTML"}
#: list[tuple[bytes, str, str]]: First bytes of a file → content type, extension.
_MAGIC = [
    (b"\xff\xd8\xff", "image/jpeg", "jpg"),
    (b"\x89PNG", "image/png", "png"),
    (b"%PDF", "application/pdf", "pdf"),
    (b"GIF8", "image/gif", "gif"),
    (b"PK\x03\x04", "application/zip", "zip"),
]


def addresses(value: str, field: str) -> list[str]:
    """Addresses of a field: separated by commas, semicolons or spaces.

    Raises:
        FatalError: A wrong address, or too many.
    """
    found = [a.strip() for a in re.split(r"[,;\s]+", value or "") if a.strip()]
    for address in found:
        if not _ADDRESS.match(address):
            raise FatalError(f"«{field}»: «{address[:60]}» — не адрес почты")
    if len(found) > MAX_TO:
        raise FatalError(f"«{field}»: не больше {MAX_TO} адресов")
    return found


class SendEmailSettings(BlockSettings):
    """Settings of ``email.send``."""

    credential_id: UUID = credential_field("Почта")
    to: str = template_field(
        "Кому",
        min_length=1,
        examples=["client@example.com"],
        description="Несколько — через запятую",
    )
    subject: str = template_field("Тема", min_length=1, max_length=500)
    text: str = template_field("Текст письма", min_length=1, max_length=100_000)
    format: str = choice_field("Оформление", _FORMATS, "text")
    cc: str = template_field("Копия", default="")
    bcc: str = template_field("Скрытая копия", default="")
    reply_to: str = template_field("Адрес для ответа (Reply-To)", default="")
    in_reply_to: str = template_field(
        "Ответ на письмо",
        default="",
        examples=["{{ n1.message_id }}"],
        description="Message-ID письма из триггера «Новое письмо»: ответ уйдёт в ту же цепочку",
    )
    files: list[str] = Field(
        default_factory=list,
        max_length=MAX_FILES,
        title="Вложения из Telegram (file_id)",
        description="Фото и файлы, полученные ботом или аккаунтом этой автоматизации",
        json_schema_extra={"items": {"type": "string", "x-template": True}},
    )


class SendEmailOutput(BlockOutput):
    """Output of ``email.send``."""

    message_id: str = Field(title="Message-ID письма")
    to: list[str] = Field(default_factory=list, title="Кому отправлено")


class SendEmail(Block[SendEmailSettings, SendEmailOutput]):
    """Sends a letter from a mailbox of the user."""

    type: ClassVar[str] = "email.send"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset(
        {
            "format",
            "cc",
            "bcc",
            "reply_to",
            "in_reply_to",
            "files",
        }
    )
    category: ClassVar[BlockCategory] = BlockCategory.ACTION
    title: ClassVar[str] = "Отправить письмо"
    description: ClassVar[str] = (
        "Отправляет письмо с вашей почты: текст или HTML, вложения из Telegram, ответ в цепочку."
    )
    credential_type: ClassVar[str | None] = EMAIL_CREDENTIAL
    timeout: ClassVar[float] = 90.0
    Settings = SendEmailSettings
    Output = SendEmailOutput
    history_fields: ClassVar[frozenset[str]] = frozenset({"message_id"})

    async def run(
        self, settings: SendEmailSettings, ctx: ExecutionContext
    ) -> BlockResult[SendEmailOutput]:
        """Send the letter.

        Raises:
            FatalError: Wrong address, too big attachments, the mail rejected the letter.
            RetryableError: The mail server or Telegram is unavailable.
        """
        to = addresses(settings.to, "Кому")
        if not to:
            raise FatalError("«Кому»: не указан адрес")
        attachments: list[tuple[str, str, bytes]] = []
        total = 0
        for index, file_id in enumerate(f for f in settings.files if str(f).strip()):
            data = await ctx.download_telegram_file(str(file_id).strip())
            total += len(data)
            if total > MAX_ATTACHMENTS:
                raise FatalError("Вложения больше 20 МБ вместе")
            content_type, extension = next(
                ((t, e) for magic, t, e in _MAGIC if data.startswith(magic)),
                ("application/octet-stream", "bin"),
            )
            attachments.append((f"file-{index + 1}.{extension}", content_type, data))
        reply_to = settings.reply_to.strip()
        if reply_to:
            addresses(reply_to, "Адрес для ответа")
        mail = OutgoingMail(
            to=to,
            subject=settings.subject.replace("\n", " ").strip(),
            text=settings.text,
            html=settings.format == "html",
            cc=addresses(settings.cc, "Копия"),
            bcc=addresses(settings.bcc, "Скрытая копия"),
            reply_to=reply_to,
            in_reply_to=settings.in_reply_to.strip(),
            attachments=attachments,
        )
        client = await ctx.email(settings.credential_id)
        message_id = await client.send(mail)
        return BlockResult(SendEmailOutput(message_id=message_id, to=to))


class EmailReceivedSettings(BlockSettings):
    """Settings of ``email.received``."""

    credential_id: UUID = credential_field("Почта")
    folder: str = Field(default="INBOX", min_length=1, title="Папка", examples=["INBOX"])
    from_contains: str = Field(default="", title="От кого содержит", examples=["@shop.ru"])
    subject_contains: str = Field(default="", title="Тема содержит", examples=["Заявка"])
    mark_seen: bool = Field(default=False, title="Отмечать письма прочитанными")

    @field_validator("folder")
    @classmethod
    def _folder(cls, value: str) -> str:
        return value.strip() or "INBOX"


class LetterAuthor(BlockOutput):
    """Sender of a letter."""

    address: str = Field(default="", title="Адрес")
    name: str = Field(default="", title="Имя")


class LetterFile(BlockOutput):
    """Attachment of a letter (its content is not kept)."""

    name: str = ""
    type: str = ""
    size: int = 0


class EmailReceivedOutput(BlockOutput):
    """Output of ``email.received``."""

    from_: LetterAuthor = Field(default_factory=LetterAuthor, alias="from", title="От кого")
    to: list[str] = Field(default_factory=list, title="Кому")
    subject: str = Field(default="", title="Тема")
    text: str = Field(default="", title="Текст письма")
    date: str = Field(default="", title="Дата")
    message_id: str = Field(default="", title="Message-ID (для ответа)")
    folder: str = Field(default="", title="Папка")
    attachments: list[LetterFile] = Field(default_factory=list, title="Вложения")


class EmailReceived(TriggerBlock[EmailReceivedSettings, EmailReceivedOutput]):
    """Starts the automation on a new letter in a folder of the mailbox."""

    type: ClassVar[str] = "email.received"
    version: ClassVar[int] = 1
    advanced_fields: ClassVar[frozenset[str]] = frozenset({"folder", "mark_seen"})
    title: ClassVar[str] = "Новое письмо"
    description: ClassVar[str] = (
        "Запускает автоматизацию, когда в ящик приходит письмо: можно отобрать по отправителю "
        "и теме. Почта проверяется раз в минуту."
    )
    credential_type: ClassVar[str | None] = EMAIL_CREDENTIAL
    trigger_kind: ClassVar[TriggerKind] = TriggerKind.EMAIL
    Settings = EmailReceivedSettings
    Output = EmailReceivedOutput
    history_fields: ClassVar[frozenset[str]] = frozenset(
        {
            "attachments[].size",
            "attachments[].type",
            "date",
            "folder",
        }
    )

    def matches(
        self, settings: EmailReceivedSettings, event: TriggerEvent
    ) -> EmailReceivedOutput | None:
        """A letter of the folder that fits «от кого» and «тема» (case does not matter)."""
        if event.kind != TriggerKind.EMAIL:
            return None
        payload = event.payload
        if str(payload.get("folder", "")).casefold() != settings.folder.casefold():
            return None
        sender = payload.get("from") or {}
        who = f"{sender.get('name', '')} <{sender.get('address', '')}>".casefold()
        if settings.from_contains.strip() and settings.from_contains.strip().casefold() not in who:
            return None
        subject = str(payload.get("subject", "")).casefold()
        if (
            settings.subject_contains.strip()
            and settings.subject_contains.strip().casefold() not in subject
        ):
            return None
        return EmailReceivedOutput.model_validate(payload)
