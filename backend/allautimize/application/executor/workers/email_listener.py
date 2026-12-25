"""Mail listener: new letters of the mailboxes of switched-on automations (IMAP, once a minute)."""

import asyncio
from typing import Any, ClassVar
from uuid import UUID

from dishka import AsyncContainer

from allautimize.application.blocks.base import (
    FatalError,
    RetryableError,
    TriggerEvent,
    TriggerKind,
)
from allautimize.application.blocks.credential_kinds import EMAIL_CREDENTIAL
from allautimize.application.clients.mail import MailBox, MailClient
from allautimize.application.executor.context import CredentialSecrets
from allautimize.application.executor.run_starter import RunStarter
from allautimize.application.executor.trigger_manager import ActiveTrigger, TriggerManager
from allautimize.application.executor.workers.base import BaseWorker
from allautimize.application.repositories.postgresql.automations import AutomationRepository
from allautimize.application.repositories.redis.locks import RedisLock
from allautimize.application.repositories.redis.trigger_cursors import TriggerCursors
from allautimize.core.logger import get_logger

__all__ = ["EmailListener"]

logger = get_logger(__name__)


class EmailListener(BaseWorker):
    """Polls every mailbox that has triggers «Новое письмо», each folder once.

    The cursor of a folder — ``UIDVALIDITY:UID`` of the last letter handled — is in Redis:
    after a restart the letters that came meanwhile still start the runs; on the first poll
    the letters already in the folder do not. A poll holds the lock ``email:poll:<credential>``
    (two executor instances never read one mailbox at once); the key
    ``email:<credential>:<validity>:<uid>:<automation>`` keeps runs unique.
    A mailbox that cannot be read shows its error on the automations (``trigger_error``).
    """

    name: ClassVar[str] = "email"
    interval: ClassVar[float] = 60.0
    #: int: Life of the poll lock, ms.
    LOCK_TTL_MS = 180_000
    #: int: Mailboxes polled at once.
    PARALLEL = 4

    def __init__(
        self, container: AsyncContainer, manager: TriggerManager, mail: MailClient
    ) -> None:
        """Init.

        Args:
            container: Container of the process.
            manager: Index of the triggers.
            mail: SMTP/IMAP functions.
        """
        super().__init__(container)
        self._manager = manager
        self._mail = mail

    async def iteration(self, request: AsyncContainer) -> None:
        """Poll the mailboxes of the switched-on triggers."""
        subscribers = self._manager.email_subscribers()
        if not subscribers:
            return
        gate = asyncio.Semaphore(self.PARALLEL)

        async def one(credential_id: UUID, triggers: list[ActiveTrigger]) -> None:
            async with gate:
                await self._poll(credential_id, triggers)

        await asyncio.gather(*(one(c, t) for c, t in subscribers.items()))

    async def _poll(self, credential_id: UUID, triggers: list[ActiveTrigger]) -> None:
        """One mailbox: every folder of its triggers."""
        owner_id = triggers[0].owner_id
        # A credential belongs to one owner: a trigger of another user with this id gets nothing.
        mine = [t for t in triggers if t.owner_id == owner_id]
        lock_key = f"email:poll:{credential_id}"
        context = {"credential_id": str(credential_id)}
        async with self._container() as request:
            locks = await request.get(RedisLock)
            token = await locks.acquire(lock_key, self.LOCK_TTL_MS)
            if token is None:
                return
            try:
                secrets = await request.get(CredentialSecrets)
                box = MailBox.of(await secrets.data(credential_id, owner_id, EMAIL_CREDENTIAL))
                folders: dict[str, bool] = {}
                for trigger in mine:
                    folder = str(getattr(trigger.settings, "folder", "INBOX"))
                    seen = bool(getattr(trigger.settings, "mark_seen", False))
                    folders[folder] = folders.get(folder, False) or seen
                for folder, mark_seen in folders.items():
                    await self._folder(request, credential_id, box, folder, mark_seen, mine)
                await self._set_error(request, mine, None)
            except FatalError as error:
                logger.warning(
                    "Mailbox cannot be read.",
                    extra={"context": {**context, "error": error.message}},
                )
                await self._set_error(request, mine, f"Почта: {error.message}")
            except RetryableError as error:
                logger.info(
                    "Mailbox is unavailable.",
                    extra={"context": {**context, "error": error.message}},
                )
            except Exception:  # boundary: one mailbox must not stop the others
                logger.exception("Mailbox poll failed.", extra={"context": context})
            finally:
                await locks.release(lock_key, token)

    async def _folder(
        self,
        request: AsyncContainer,
        credential_id: UUID,
        box: MailBox,
        folder: str,
        mark_seen: bool,
        triggers: list[ActiveTrigger],
    ) -> None:
        """New letters of a folder → runs of the triggers they fit."""
        cursors = await request.get(TriggerCursors)
        key = f"email:{credential_id}:{folder}"
        saved = await cursors.value(key)
        after = None
        if saved:
            validity, _, uid = saved.partition(":")
            after = (int(validity), int(uid))
        (validity, last), letters = await self._mail.new_letters(box, folder, after, mark_seen)
        starter = await request.get(RunStarter)
        for letter in letters:
            await self._start(
                starter, credential_id, validity, letter.uid, letter.payload, triggers
            )
            await cursors.set_value(key, f"{validity}:{letter.uid}")
        await cursors.set_value(key, f"{validity}:{last}")

    @staticmethod
    async def _start(
        starter: RunStarter,
        credential_id: UUID,
        validity: int,
        uid: int,
        payload: dict[str, Any],
        triggers: list[ActiveTrigger],
    ) -> None:
        """Start the automations whose triggers fit the letter."""
        event = TriggerEvent(TriggerKind.EMAIL, payload)
        for trigger in triggers:
            output = trigger.block.matches(trigger.settings, event)
            if output is None:
                continue
            data = output.model_dump(mode="json", by_alias=True)
            if not trigger.passes(data):
                continue
            await starter.start(
                trigger.automation_id,
                trigger.version,
                data,
                dedup_key=f"email:{credential_id}:{validity}:{uid}:{trigger.automation_id}",
                owner_id=trigger.owner_id,
                trigger_node_id=trigger.node_id,
            )

    @staticmethod
    async def _set_error(
        request: AsyncContainer, triggers: list[ActiveTrigger], error: str | None
    ) -> None:
        """Show on the site why the trigger does not work (or that it works again)."""
        try:
            await (await request.get(AutomationRepository)).set_trigger_error(
                list({t.automation_id for t in triggers}), error
            )
        except Exception:  # boundary: the database may be the failure itself
            logger.exception("Trigger error is not saved.")
