"""Mailboxes of users: sending over SMTP, new letters over IMAP.

The standard ``smtplib``/``imaplib`` run in a thread (they block), each call with its own
connection and timeout. Servers are checked like the addresses of «HTTP-запрос»: only public
ones (:func:`public_addresses`). Only encrypted connections: SSL on 465/993, STARTTLS
otherwise. The password is never logged.
"""

import asyncio
import email
import email.policy
import imaplib
import re
import smtplib
import ssl
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formataddr, getaddresses, make_msgid, parseaddr, parsedate_to_datetime
from html.parser import HTMLParser
from typing import Any, cast

from allautimize.application.blocks.base import FatalError, OutgoingMail, RetryableError
from allautimize.application.clients.safe_http import public_addresses
from allautimize.core.logger import get_logger

__all__ = ["MailBox", "MailClient", "Letter", "html_to_text", "MAX_TEXT"]

logger = get_logger(__name__)

#: int: Timeout of one connection, seconds.
TIMEOUT = 20
#: int: Longest text of a letter given to a run, characters.
MAX_TEXT = 50_000
#: int: Letters read in one poll of a folder.
BATCH = 20
#: int: Biggest letter read, bytes (bigger ones come without their text).
MAX_LETTER = 25 * 1024 * 1024


@dataclass(frozen=True)
class MailBox:
    """Servers and login of a mailbox (fields of ``EmailData``).

    Attributes:
        address: Address, also the login.
        password: App password.
        sender_name: Name in «От кого».
        smtp_host: SMTP server.
        smtp_port: SMTP port (465 — SSL, else STARTTLS).
        imap_host: IMAP server.
        imap_port: IMAP port (993 — SSL, else STARTTLS).
    """

    address: str
    password: str
    sender_name: str
    smtp_host: str
    smtp_port: int
    imap_host: str
    imap_port: int

    @classmethod
    def of(cls, data: dict[str, Any]) -> "MailBox":
        """From the decrypted fields of an email credential."""
        return cls(
            address=str(data["address"]),
            password=str(data["password"]),
            sender_name=str(data.get("sender_name") or ""),
            smtp_host=str(data["smtp_host"]),
            smtp_port=int(data["smtp_port"]),
            imap_host=str(data["imap_host"]),
            imap_port=int(data["imap_port"]),
        )


@dataclass(frozen=True)
class Letter:
    """A new letter: what a trigger gives to a run.

    Attributes:
        uid: IMAP UID in the folder.
        payload: Output of the trigger (JSON).
    """

    uid: int
    payload: dict[str, Any] = field(default_factory=dict)


class _Text(HTMLParser):
    """Text of HTML: tags dropped, blocks on new lines, scripts and styles skipped."""

    _BLOCKS = {"p", "div", "br", "tr", "li", "h1", "h2", "h3", "h4", "table", "blockquote"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._skip = 0

    def handle_starttag(self, tag: str, attrs: Any) -> None:
        if tag in ("script", "style", "head"):
            self._skip += 1
        elif tag in self._BLOCKS:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style", "head") and self._skip:
            self._skip -= 1
        elif tag in self._BLOCKS:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self._skip:
            self.parts.append(data)


def html_to_text(html: str) -> str:
    """Readable text of an HTML letter."""
    parser = _Text()
    parser.feed(html)
    text = "".join(parser.parts)
    text = re.sub(r"[ \t\xa0]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n\n", text).strip()


def _error(error: BaseException) -> FatalError | RetryableError:
    """Error of a block for an SMTP/IMAP error."""
    if isinstance(error, smtplib.SMTPAuthenticationError) or (
        isinstance(error, imaplib.IMAP4.error) and "auth" in str(error).lower()
    ):
        return FatalError(
            "Почта не приняла пароль: нужен пароль приложения, а не обычный пароль ящика"
        )
    if isinstance(error, smtplib.SMTPRecipientsRefused):
        return FatalError("Почта не приняла адрес получателя: проверьте его")
    if isinstance(error, smtplib.SMTPDataError):
        raw_detail = error.smtp_error
        detail = (
            raw_detail.decode(errors="replace")
            if isinstance(raw_detail, bytes)
            else str(raw_detail)
        )
        if error.smtp_code in (550, 554) and "spam" in detail.lower():
            return FatalError("Почта сочла письмо спамом и не отправила его")
        if 400 <= error.smtp_code < 500:
            return RetryableError("Почта просит повторить позже")
        return FatalError(f"Почта отклонила письмо: {detail[:200]}")
    if isinstance(error, (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError)):
        return RetryableError("Почтовый сервер недоступен")
    if isinstance(error, (TimeoutError, ConnectionError, OSError)):
        return RetryableError("Почтовый сервер недоступен")
    if isinstance(error, imaplib.IMAP4.error):
        return FatalError(f"Почта отказала: {str(error)[:200]}")
    if isinstance(error, smtplib.SMTPException):
        return FatalError(f"Почта отказала: {str(error)[:200]}")
    logger.warning("Unexpected mail error.", extra={"context": {"error": repr(error)}})
    return FatalError("Ошибка почты")


async def _run(func: Any, *args: Any) -> Any:
    """A blocking call in a thread; its errors become errors of blocks."""
    try:
        return await asyncio.wait_for(asyncio.to_thread(func, *args), TIMEOUT * 3)
    except (FatalError, RetryableError):
        raise
    except Exception as error:  # noqa: BLE001 - every SMTP/IMAP error is mapped
        raise _error(error) from error


def _smtp(box: MailBox) -> smtplib.SMTP:
    """Logged-in SMTP connection."""
    context = ssl.create_default_context()
    smtp: smtplib.SMTP
    if box.smtp_port == 465:
        smtp = smtplib.SMTP_SSL(box.smtp_host, box.smtp_port, timeout=TIMEOUT, context=context)
    else:
        smtp = smtplib.SMTP(box.smtp_host, box.smtp_port, timeout=TIMEOUT)
        smtp.starttls(context=context)
    smtp.login(box.address, box.password)
    return smtp


def _imap(box: MailBox) -> imaplib.IMAP4:
    """Logged-in IMAP connection."""
    context = ssl.create_default_context()
    imap: imaplib.IMAP4
    if box.imap_port == 993:
        imap = imaplib.IMAP4_SSL(box.imap_host, box.imap_port, ssl_context=context, timeout=TIMEOUT)
    else:
        imap = imaplib.IMAP4(box.imap_host, box.imap_port, timeout=TIMEOUT)
        imap.starttls(ssl_context=context)
    imap.login(box.address, box.password)
    return imap


def _quote(folder: str) -> str:
    return '"' + folder.replace("\\", "\\\\").replace('"', '\\"') + '"'


class MailClient:
    """Functions of mailboxes. No state: the box comes with every call."""

    async def _check_hosts(self, box: MailBox, smtp: bool, imap: bool) -> None:
        if smtp:
            await public_addresses(box.smtp_host, box.smtp_port)
        if imap:
            await public_addresses(box.imap_host, box.imap_port)

    async def check(self, box: MailBox) -> dict[str, str]:
        """Log in to SMTP and IMAP.

        Returns:
            ``smtp`` and ``imap``: «ok» or the text of the problem.
        """
        result: dict[str, str] = {}
        for kind, connect in (("smtp", _smtp), ("imap", _imap)):
            try:
                await self._check_hosts(box, kind == "smtp", kind == "imap")
                conn = await _run(connect, box)
                await _run(conn.quit if kind == "smtp" else conn.logout)
                result[kind] = "ok"
            except (FatalError, RetryableError) as error:
                result[kind] = error.message
        return result

    async def send(self, box: MailBox, mail: OutgoingMail) -> str:
        """Send a letter.

        Returns:
            Its ``Message-ID``.

        Raises:
            FatalError: Wrong password or address, the letter is rejected.
            RetryableError: The server is unavailable.
        """
        message = EmailMessage()
        message["From"] = (
            formataddr((box.sender_name, box.address)) if box.sender_name else box.address
        )
        message["To"] = ", ".join(mail.to)
        if mail.cc:
            message["Cc"] = ", ".join(mail.cc)
        message["Subject"] = mail.subject
        message_id = make_msgid(domain=box.address.split("@")[-1])
        message["Message-ID"] = message_id
        if mail.reply_to:
            message["Reply-To"] = mail.reply_to
        if mail.in_reply_to:
            message["In-Reply-To"] = mail.in_reply_to
            message["References"] = mail.in_reply_to
        if mail.html:
            message.set_content(html_to_text(mail.text))
            message.add_alternative(mail.text, subtype="html")
        else:
            message.set_content(mail.text)
        for name, content_type, data in mail.attachments:
            main, _, sub = content_type.partition("/")
            message.add_attachment(
                data, maintype=main or "application", subtype=sub or "octet-stream", filename=name
            )
        await self._check_hosts(box, True, False)

        def send() -> None:
            smtp = _smtp(box)
            try:
                smtp.send_message(message, to_addrs=[*mail.to, *mail.cc, *mail.bcc])
            finally:
                try:
                    smtp.quit()
                except smtplib.SMTPException:
                    pass

        await _run(send)
        return message_id

    async def folders(self, box: MailBox) -> list[str]:
        """Folders of the mailbox.

        Raises:
            FatalError: Wrong password, IMAP is off.
            RetryableError: The server is unavailable.
        """
        await self._check_hosts(box, False, True)

        def read() -> list[str]:
            imap = _imap(box)
            try:
                status, lines = imap.list()
                names = []
                for line in lines or []:
                    raw = line.decode(errors="replace") if isinstance(line, bytes) else str(line)
                    if "\\Noselect" in raw:
                        continue
                    found = re.search(r'"([^"]*)"\s*$|(\S+)\s*$', raw)
                    if found:
                        names.append(found.group(1) or found.group(2))
                return names
            finally:
                imap.logout()

        return list(await _run(read))

    async def new_letters(
        self, box: MailBox, folder: str, after: tuple[int, int] | None, mark_seen: bool
    ) -> tuple[tuple[int, int], list[Letter]]:
        """Letters of a folder newer than the cursor.

        Args:
            box: Mailbox.
            folder: Folder, e.g. ``INBOX``.
            after: (UIDVALIDITY, last UID handled); ``None`` — the first poll: letters already
                there do not count, only the cursor is returned.
            mark_seen: Mark the letters read.

        Returns:
            The new cursor and the letters, oldest first (at most :data:`BATCH`).

        Raises:
            FatalError: Wrong password, no such folder.
            RetryableError: The server is unavailable.
        """
        await self._check_hosts(box, False, True)

        def read() -> tuple[tuple[int, int], list[Letter]]:
            imap = _imap(box)
            try:
                status, data = imap.select(_quote(folder), readonly=not mark_seen)
                if status != "OK":
                    raise FatalError(f"Нет папки «{folder}» в ящике")
                validity_raw = (imap.untagged_responses.get("UIDVALIDITY") or [b"0"])[0]
                validity = int(validity_raw if isinstance(validity_raw, bytes) else b"0")
                status, data = imap.uid("SEARCH", "ALL")
                uids = sorted(int(u) for u in (data[0] or b"").split())
                last = uids[-1] if uids else 0
                if after is None or after[0] != validity:
                    return (validity, last), []
                fresh = [u for u in uids if u > after[1]][:BATCH]
                letters = []
                for uid in fresh:
                    status, sized = imap.uid("FETCH", str(uid), "(RFC822.SIZE)")
                    size_match = re.search(rb"RFC822\.SIZE (\d+)", (sized or [b""])[0] or b"")
                    size = int(size_match.group(1)) if size_match else 0
                    body = b""
                    if size <= MAX_LETTER:
                        status, parts = imap.uid("FETCH", str(uid), "(BODY.PEEK[])")
                        body = next(
                            (p[1] for p in parts or [] if isinstance(p, tuple) and len(p) > 1), b""
                        )
                    if mark_seen:
                        imap.uid("STORE", str(uid), "+FLAGS", "(\\Seen)")
                    letters.append(Letter(uid, letter_payload(body, folder, size)))
                return (validity, fresh[-1] if fresh else after[1]), letters
            finally:
                imap.logout()

        result: tuple[tuple[int, int], list[Letter]] = await _run(read)
        return result


def letter_payload(raw: bytes, folder: str, size: int = 0) -> dict[str, Any]:
    """Output of the trigger «Новое письмо» for the bytes of a letter."""
    message = cast(EmailMessage, email.message_from_bytes(raw or b"", policy=email.policy.default))
    name, address = parseaddr(str(message.get("From", "")))
    to = [addr for _, addr in getaddresses([str(message.get("To", ""))]) if addr]
    try:
        date = parsedate_to_datetime(str(message.get("Date"))).isoformat()
    except (TypeError, ValueError):
        date = ""
    text = ""
    found = message.get_body(preferencelist=("plain", "html")) if raw else None
    body = cast(EmailMessage, found) if found is not None else None
    if body is not None:
        try:
            content = body.get_content()
        except (LookupError, ValueError):
            content = ""
        text = html_to_text(content) if body.get_content_type() == "text/html" else str(content)
    attachments = [
        {
            "name": part.get_filename() or "без имени",
            "type": part.get_content_type(),
            "size": len(part.get_payload(decode=True) or b""),
        }
        for part in (message.iter_attachments() if raw else [])
    ]
    return {
        "folder": folder,
        "from": {"address": address, "name": name},
        "to": to,
        "subject": str(message.get("Subject", "")),
        "text": text.strip()[:MAX_TEXT],
        "date": date,
        "message_id": str(message.get("Message-ID", "")),
        "attachments": attachments,
        "too_big": size > MAX_LETTER,
    }
