"""Telegram listener: long polling of the bots and listening of the accounts of automations."""

import asyncio
import contextlib
from typing import ClassVar
from uuid import UUID

from dishka import AsyncContainer

from allautimize.application.blocks.base import (
    FatalError,
    RetryableError,
    TriggerEvent,
    TriggerKind,
)
from allautimize.application.clients.bot import TelegramBotClient, TelegramBots, TelegramUpdate
from allautimize.application.clients.telegram_user import TelegramAccounts
from allautimize.application.executor.context import CredentialSecrets
from allautimize.application.executor.metrics import ExecutorMetrics
from allautimize.application.executor.run_starter import RunStarter
from allautimize.application.executor.trigger_manager import ActiveTrigger, TriggerManager
from allautimize.application.executor.wait_resolver import WaitResolver
from allautimize.application.executor.workers.base import BaseWorker
from allautimize.application.models.db.waits import Wait
from allautimize.application.repositories.postgresql.automations import AutomationRepository
from allautimize.application.repositories.postgresql.telegram_peers import (
    Peer,
    TelegramPeerRepository,
)
from allautimize.application.repositories.postgresql.waits import WaitRepository
from allautimize.application.repositories.redis.locks import RedisLock
from allautimize.application.repositories.redis.trigger_cursors import TriggerCursors
from allautimize.core.logger import get_logger

__all__ = ["TelegramListener"]

logger = get_logger(__name__)


class TelegramListener(BaseWorker):
    """One long polling per bot credential, even if the bot is in several automations.

    The worker loop keeps a polling task for every bot that has subscribers. A polling
    holds the lock ``tg:poll:<credential_id>``, so two executor instances never poll one
    bot (Telegram allows one). The ``offset`` is in Redis: after a restart the polling goes
    on from the first update not handled. Every update goes through ``matches`` of all
    automations of the bot; the key ``tg:<credential_id>:<update_id>:<automation_id>``
    keeps runs unique.

    When the bot cannot be polled («another program polls it», «token revoked») the text
    goes to ``trigger_error`` of its automations (Р6); a successful poll clears it.

    A bot is polled also while runs wait for its messages or reactions (Р7): each update goes
    through ``on_event`` of the waiting nodes, a fitting one goes on with its run.

    A Telegram account (userbot) is listened to the same way: its connection pushes new
    messages (in the Bot API shape) and a «poll» takes them. Messages that came while nobody
    listened are not kept (as the first polling of a bot skips old updates).
    """

    name: ClassVar[str] = "telegram"
    interval: ClassVar[float] = 5.0
    #: int: How long Telegram holds a poll without updates, seconds.
    POLL_TIMEOUT = 25
    #: int: Life of the polling lock, ms; longer than one poll (``POLL_TIMEOUT`` + HTTP timeout).
    LOCK_TTL_MS = 60_000
    #: float: Pause before trying the lock of a bot polled by another instance, seconds.
    LOCK_RETRY = 15.0
    #: float: Pause after the bot cannot be polled (conflict, revoked token), seconds.
    FATAL_PAUSE = 30.0
    #: float: Pause after a temporary failure, seconds.
    RETRY_PAUSE = 5.0

    def __init__(
        self,
        container: AsyncContainer,
        manager: TriggerManager,
        bots: TelegramBots,
        client: TelegramBotClient,
        metrics: ExecutorMetrics,
        accounts: TelegramAccounts | None = None,
    ) -> None:
        """Init.

        Args:
            container: Container of the process.
            manager: Index of the triggers.
            bots: Bots of the process.
            client: Functions of the bots.
            metrics: Metrics of the process.
            accounts: Telegram accounts of the process (userbots).
        """
        super().__init__(container)
        self._metrics = metrics
        self._manager = manager
        self._bots = bots
        self._client = client
        self._accounts = accounts or TelegramAccounts()
        self._pollings: dict[UUID, asyncio.Task[None]] = {}
        # Accounts being listened to → their session (to stop keeping their messages).
        self._sessions: dict[UUID, str] = {}
        # Bots with waiting runs → owner of the waits; refreshed every iteration.
        self._wait_owners: dict[UUID, UUID] = {}

    async def iteration(self, request: AsyncContainer) -> None:
        """Start pollings of new bots and stop pollings of bots without subscribers."""
        self._wait_owners = await (await request.get(WaitRepository)).credentials()
        wanted = set(self._manager.telegram_subscribers()) | set(self._wait_owners)
        for credential_id in list(self._pollings):
            if credential_id not in wanted:
                self._pollings.pop(credential_id).cancel()
        for credential_id in wanted:
            task = self._pollings.get(credential_id)
            if task is None or task.done():
                self._pollings[credential_id] = asyncio.create_task(
                    self._poll(credential_id), name=f"telegram:{credential_id}"
                )
        self._metrics.set_polled_bots(len(self._pollings))

    async def on_stop(self) -> None:
        """Stop all pollings; each one frees its lock."""
        tasks = list(self._pollings.values())
        self._pollings.clear()
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _poll(self, credential_id: UUID) -> None:
        """Polling of one bot while it has triggers or waiting runs."""
        lock_key = f"tg:poll:{credential_id}"
        context = {"credential_id": str(credential_id)}
        lock: str | None = None
        try:
            while (owner_id := self._owner(credential_id)) is not None:
                subscribers = self._manager.telegram_subscribers().get(credential_id, [])
                pause = 0.0
                try:
                    async with self._container() as request:
                        lock = await self._hold(await request.get(RedisLock), lock_key, lock)
                        if lock is None:
                            pause = self.LOCK_RETRY
                        else:
                            await self._poll_once(request, credential_id, owner_id, subscribers)
                except asyncio.CancelledError:
                    raise
                except FatalError as error:
                    logger.warning(
                        "Telegram bot cannot be polled.",
                        extra={"context": {**context, "error": error.message}},
                    )
                    await self._set_error(subscribers, error.message)
                    pause = self.FATAL_PAUSE
                except RetryableError as error:
                    pause = error.retry_after or self.RETRY_PAUSE
                except Exception:  # boundary: the polling must live on
                    logger.exception("Telegram polling failed.", extra={"context": context})
                    pause = self.RETRY_PAUSE
                if pause:
                    await self.pause(pause)
        finally:
            session = self._sessions.pop(credential_id, None)
            if session is not None:
                self._accounts.stop_listening(session)
            if lock is not None:
                with contextlib.suppress(Exception):
                    async with self._container() as request:
                        await (await request.get(RedisLock)).release(lock_key, lock)

    def _owner(self, credential_id: UUID) -> UUID | None:
        """Owner of the bot if it still has triggers or waits, else ``None`` (stop polling)."""
        subscribers = self._manager.telegram_subscribers().get(credential_id)
        if subscribers:
            return subscribers[0].owner_id
        return self._wait_owners.get(credential_id)

    async def _hold(self, locks: RedisLock, key: str, token: str | None) -> str | None:
        """Extend the polling lock, or try to take it."""
        if token is not None and await locks.extend(key, token, self.LOCK_TTL_MS):
            return token
        return await locks.acquire(key, self.LOCK_TTL_MS)

    async def _poll_once(
        self,
        request: AsyncContainer,
        credential_id: UUID,
        owner_id: UUID,
        subscribers: list[ActiveTrigger],
    ) -> None:
        """One long poll of the bot (or the account), the runs for its updates and the waits."""
        cursors = await request.get(TriggerCursors)
        secrets = await request.get(CredentialSecrets)
        secret = await secrets.telegram(credential_id, owner_id)
        bot = None
        if isinstance(secret, str):
            bot = self._bots.get(secret)
            offset = await cursors.telegram_offset(str(credential_id))
            if offset is None:
                # First polling of the bot: messages sent before the automation was switched
                # on do not start it. -1 confirms everything up to the last update.
                skipped = await self._client.get_updates(bot, -1, 0)
                if skipped:
                    offset = skipped[-1].update_id + 1
                    await cursors.set_telegram_offset(str(credential_id), offset)
            updates = await self._client.get_updates(bot, offset, self.POLL_TIMEOUT)
        else:
            session = secret.session.get_secret_value()
            self._sessions[credential_id] = session
            updates = await self._accounts.updates(
                secret.api_id, secret.api_hash.get_secret_value(), session, self.POLL_TIMEOUT
            )
        if subscribers:
            await (await request.get(AutomationRepository)).set_trigger_error(
                [s.automation_id for s in subscribers], None
            )
        if not updates:
            return
        await self._remember_peers(request, credential_id, updates)
        # The poll lasts up to POLL_TIMEOUT: automations switched on or off meanwhile count.
        subscribers = self._manager.telegram_subscribers().get(credential_id, [])
        starter = await request.get(RunStarter)
        resolver = await request.get(WaitResolver)
        # A credential belongs to one owner: a trigger or a wait of another user with this id
        # (it does not pass publication) gets nothing.
        mine = [s for s in subscribers if s.owner_id == owner_id]
        waits = [
            w
            for w in await (await request.get(WaitRepository)).list_for_credential(credential_id)
            if w.owner_id == owner_id
        ]
        for update in updates:
            if update.callback is not None and bot is not None:
                # Telegram waits for the answer to a button press for a few seconds only.
                await self._client.answer_callback(bot, str(update.callback.get("id", "")))
            await self._handle(starter, credential_id, update, mine)
            waits = await self._resolve_waits(resolver, update, waits)
            if bot is not None:
                await cursors.set_telegram_offset(str(credential_id), update.update_id + 1)

    @staticmethod
    async def _handle(
        starter: RunStarter,
        credential_id: UUID,
        update: TelegramUpdate,
        subscribers: list[ActiveTrigger],
    ) -> None:
        """Start the automations whose triggers fit the update."""
        if update.message is not None:
            event = TriggerEvent(TriggerKind.TELEGRAM_MESSAGE, update.message)
        elif update.reaction is not None:
            event = TriggerEvent(TriggerKind.TELEGRAM_REACTION, update.reaction)
        elif update.callback is not None:
            event = TriggerEvent(TriggerKind.TELEGRAM_CALLBACK, update.callback)
        else:
            return
        for trigger in subscribers:
            if trigger.kind != event.kind:
                continue
            output = trigger.block.matches(trigger.settings, event)
            if output is None:
                continue
            data = output.model_dump(mode="json", by_alias=True)
            if not trigger.passes(data):
                continue  # conditions after the trigger send it nowhere: no run, no limit spent
            await starter.start(
                trigger.automation_id,
                trigger.version,
                data,
                # Ключ — на автоматизацию: одно событие запускает её один раз, от первого
                # подошедшего триггера (несколько триггеров одной схемы).
                dedup_key=f"tg:{credential_id}:{update.dedup}:{trigger.automation_id}",
                owner_id=trigger.owner_id,
                trigger_node_id=trigger.node_id,
            )

    @staticmethod
    async def _resolve_waits(
        resolver: WaitResolver, update: TelegramUpdate, waits: list[Wait]
    ) -> list[Wait]:
        """Go on with the runs whose waits fit the update.

        Returns:
            Waits still waiting after the update.
        """
        if update.message is not None:
            event = TriggerEvent(TriggerKind.TELEGRAM_MESSAGE, update.message)
        elif update.reaction is not None:
            event = TriggerEvent(TriggerKind.TELEGRAM_REACTION, update.reaction)
        elif update.callback is not None:
            event = TriggerEvent(TriggerKind.TELEGRAM_CALLBACK, update.callback)
        else:
            return waits
        left: list[Wait] = []
        for wait in waits:
            block = resolver.block_of(wait)
            if wait.kind != event.kind.value or block is None:
                left.append(wait)
                continue
            try:
                result = block.on_event(block.parse_settings(wait.settings), event)
            except FatalError:
                result = None  # settings of an old version: the deadline resolves the wait
            if result is None:
                left.append(wait)
            else:
                await resolver.event(wait, result)
        return left

    @staticmethod
    async def _remember_peers(
        request: AsyncContainer, credential_id: UUID, updates: list[TelegramUpdate]
    ) -> None:
        """Remember the authors: a bot finds them by @username and knows who wrote in private.

        A failure is logged, not raised: the updates are handled anyway.
        """
        peers: dict[int, Peer] = {}
        for update in updates:
            raw = update.message or update.callback or update.reaction or {}
            sender = raw.get("from") or raw.get("user") or {}
            user_id = sender.get("id")
            if not isinstance(user_id, int) or user_id <= 0 or sender.get("is_bot"):
                continue
            chat = raw.get("chat") or (raw.get("message") or {}).get("chat") or {}
            private = chat.get("type") == "private"
            known = peers.get(user_id)
            peers[user_id] = Peer(
                user_id=user_id,
                username=str(sender.get("username") or ""),
                first_name=str(sender.get("first_name") or ""),
                private=private or bool(known and known.private),
            )
        try:
            await (await request.get(TelegramPeerRepository)).remember(
                credential_id, list(peers.values())
            )
        except Exception:  # boundary: the peers are a convenience, the runs matter
            logger.exception("Telegram peers are not saved.")

    async def _set_error(self, subscribers: list[ActiveTrigger], error: str) -> None:
        """Show on the site why the trigger does not work."""
        try:
            async with self._container() as request:
                await (await request.get(AutomationRepository)).set_trigger_error(
                    [s.automation_id for s in subscribers], error
                )
        except Exception:  # boundary: the database may be the failure itself
            logger.exception("Trigger error is not saved.")
