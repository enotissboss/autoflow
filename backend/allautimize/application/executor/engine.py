"""Engine: runs the graph of an automation for one queued run.

Order of nodes is topological, every node runs at most once. A node runs if at least one
incoming edge is active: its source ran and went on through the port of this edge.
Otherwise the node is ``skipped`` (for example, the other branch of a condition).

The run continues after a redelivery of the task: steps already saved are not repeated,
their outputs are taken from the database. Delivery is «at least once»: a step that did
its work but was not saved yet (the process died) runs again.

A waiting block (Р7) pauses the run: its step and the run become ``waiting`` and a row of
``execution_waits`` keeps the subscription. When the event comes (or the time is out) the
step is saved with its result and the run is queued again: the walk goes on from there.

One run is executed by one instance at a time: the lock ``run:<execution_id>``. A second
delivery of a run being executed is dropped; if the instance died, the reconcile queues the
run again when the lock has expired (``workers/reconciler.py``). The lock is checked before
every step: if Redis lost it (a restart), it is taken again; if another instance has it, the
run stops here — a step is never executed twice at once.

At most ``EXECUTOR__USER_MAX_RUNNING`` runs of one user are executed at once (stage 13): a
run over the limit goes back to the queue a few seconds later.
"""

import asyncio
from collections import deque
from datetime import UTC, datetime
from time import monotonic
from typing import Any
from uuid import UUID

from allautimize.application.blocks.base import (
    MAX_WAIT,
    STOP_PORT,
    BlockOutput,
    BlockResult,
    FatalError,
    RetryableError,
    TriggerBlock,
    WaitBlock,
    WaitFor,
)
from allautimize.application.blocks.credential_kinds import overlaps
from allautimize.application.blocks.registry import AnyBlock, BlockRegistry
from allautimize.application.blocks.telegram.base import TELEGRAM_CREDENTIAL
from allautimize.application.blocks.templates import ITEM_REFS, render
from allautimize.application.clients.bot import TelegramBotClient, TelegramBots
from allautimize.application.clients.google_sheets import GoogleSheetsClient
from allautimize.application.clients.mail import MailClient
from allautimize.application.clients.openrouter import OpenRouterClient
from allautimize.application.clients.safe_http import SafeHttp
from allautimize.application.clients.telegram_user import TelegramAccounts
from allautimize.application.executor.browser import BrowserClient
from allautimize.application.executor.context import CredentialSecrets, RunContext
from allautimize.application.executor.explorers import ExplorerClients
from allautimize.application.executor.metrics import ExecutorMetrics
from allautimize.application.executor.run_starter import RunStarter
from allautimize.application.models.app.graph import Edge, Graph, Node
from allautimize.application.models.db.executions import (
    Execution,
    ExecutionStatus,
    SaveStepCommand,
    StepStatus,
)
from allautimize.application.models.db.waits import CreateWaitCommand, Wait
from allautimize.application.models.messages.runs import RunMessage
from allautimize.application.repositories.postgresql.ai_usage import AiUsageRepository
from allautimize.application.repositories.postgresql.automations import AutomationRepository
from allautimize.application.repositories.postgresql.executions import ExecutionRepository
from allautimize.application.repositories.postgresql.node_states import NodeStateRepository
from allautimize.application.repositories.postgresql.telegram_peers import TelegramPeerRepository
from allautimize.application.repositories.postgresql.values import ValuesRepository
from allautimize.application.repositories.postgresql.waits import WaitRepository
from allautimize.application.repositories.rabbitmq.publishers import RunPublisher
from allautimize.application.repositories.redis.ai_quota import AiQuota
from allautimize.application.repositories.redis.locks import RedisLock
from allautimize.application.repositories.redis.rate_limiter import RateLimiter
from allautimize.application.repositories.redis.screenshots import ScreenshotStore
from allautimize.core.logger import get_logger
from allautimize.core.models.exceptions.repository import EmptyResult
from allautimize.core.settings import settings

__all__ = ["Engine", "MAX_RETRY_PAUSE", "run_lock_key", "run_lock_ttl_ms"]

logger = get_logger(__name__)

#: float: Longest pause before a retry inside one delivery, seconds.
#: Longer pauses need delayed retries through RabbitMQ (stage 10).
MAX_RETRY_PAUSE = 20.0

#: str: Text for the user when a block fails with an unexpected error.
_INTERNAL_STEP_ERROR = "Внутренняя ошибка блока"


def run_lock_key(execution_id: UUID) -> str:
    """Lock of a run being executed."""
    return f"run:{execution_id}"


def run_lock_ttl_ms() -> int:
    """Life of the run lock: the longest delivery and a margin, ms."""
    return (settings.EXECUTOR.RUN_TIMEOUT + 60) * 1000


#: float: Pause before a run over the user's limit is queued again, seconds.
POSTPONE = 3.0


class _LockLost(Exception):
    """Another instance took the run: this one stops without finishing it."""


class _Paused(Exception):
    """The run waits for an event: it is not finished."""


class _StepFailed(Exception):
    """The run stops: a step failed. ``message`` is the error of the run for the user."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class _CallFailed(Exception):
    """A block call failed after all attempts."""

    def __init__(self, message: str, attempts: int) -> None:
        super().__init__(message)
        self.message = message
        self.attempts = attempts


class Engine:
    """Runs queued runs. One object per task (``Scope.REQUEST``): it has no state."""

    def __init__(
        self,
        executions: ExecutionRepository,
        automations: AutomationRepository,
        waits: WaitRepository,
        locks: RedisLock,
        limiter: RateLimiter,
        runs: RunPublisher,
        secrets: CredentialSecrets,
        registry: BlockRegistry,
        bots: TelegramBots,
        telegram_client: TelegramBotClient,
        sheets: GoogleSheetsClient,
        openrouter: OpenRouterClient,
        ai_quota: AiQuota,
        ai_usage: AiUsageRepository,
        metrics: ExecutorMetrics,
        values: ValuesRepository,
        accounts: TelegramAccounts,
        http: SafeHttp,
        mail: MailClient,
        peers: TelegramPeerRepository,
        explorers: ExplorerClients,
        node_states: NodeStateRepository,
        browser: BrowserClient,
        shots: ScreenshotStore,
        starter: RunStarter,
    ) -> None:
        """Init engine.

        Args:
            executions: Runs and their steps.
            automations: Graphs of published versions and owners of automations.
            waits: Pauses of runs at waiting blocks.
            locks: Lock of a run being executed.
            limiter: Rate limits of Telegram sends.
            runs: Publisher of run tasks (a run over the user's limit goes back).
            secrets: Secrets of credentials for the context of a run.
            registry: Known blocks.
            bots: Bots of the process.
            telegram_client: Functions of the bots.
            sheets: Google Sheets API.
            openrouter: AI of the project.
            ai_quota: Daily limit of AI requests.
            ai_usage: Spending of OpenRouter keys.
            metrics: Metrics of the process.
            values: Values of automations between runs («Запомнить / Взять значение»).
            accounts: Telegram accounts of the process (userbots).
            http: Requests to public addresses.
            mail: SMTP/IMAP functions.
            peers: People the bots saw.
            explorers: Clients of the blockchain explorers («Крипто»).
            node_states: States of nodes between runs («только новые с прошлого запуска»).
            browser: Scenarios of «Действия на сайте» in the ``browser`` processes.
            shots: Screenshots of runs: deleted when a run finishes.
            starter: Starts the runs of «Запустить для каждого».
        """
        self._executions = executions
        self._automations = automations
        self._waits = waits
        self._locks = locks
        self._limiter = limiter
        self._runs = runs
        self._lock: str | None = None
        self._secrets = secrets
        self._registry = registry
        self._bots = bots
        self._telegram_client = telegram_client
        self._accounts = accounts
        self._http = http
        self._mail = mail
        self._peers = peers
        self._sheets = sheets
        self._openrouter = openrouter
        self._ai_quota = ai_quota
        self._ai_usage = ai_usage
        self._metrics = metrics
        self._values = values
        self._explorers = explorers
        self._node_states = node_states
        self._browser = browser
        self._shots = shots
        self._starter = starter

    async def execute(self, execution_id: UUID) -> None:
        """Run a queued run to the end and save its steps and result.

        A finished or unknown run is skipped: it is a repeated delivery.

        Args:
            execution_id: Row of ``executions``.
        """
        context: dict[str, Any] = {"execution_id": str(execution_id)}
        lock = await self._locks.acquire(run_lock_key(execution_id), run_lock_ttl_ms())
        if lock is None:
            logger.info("Run is executed by another instance.", extra={"context": context})
            return
        self._lock = lock
        try:
            await self._execute(execution_id, context)
        except _LockLost:
            logger.warning("Run lock is taken by another instance.", extra={"context": context})
            return
        finally:
            if self._lock is not None:
                await self._locks.release(run_lock_key(execution_id), self._lock)

    async def _execute(self, execution_id: UUID, context: dict[str, Any]) -> None:
        """Run the run under its lock."""
        started = await self._start(execution_id, context)
        if started is None:
            return
        execution, graph, owner_id = started

        ctx = self._context(execution, owner_id, self._telegram_credentials(graph))
        run_timeout = settings.EXECUTOR.RUN_TIMEOUT
        try:
            async with asyncio.timeout(run_timeout):
                await self._walk(graph, ctx, context, self._fired(graph, execution))
        except _Paused:
            await self._save_states(ctx)
            logger.info("Run is waiting for an event.", extra={"context": context})
        except _StepFailed as error:
            await self._finish(execution_id, ExecutionStatus.FAILED, error.message)
        except TimeoutError:
            await self._finish(
                execution_id,
                ExecutionStatus.FAILED,
                f"Превышено время выполнения автоматизации ({run_timeout} с)",
            )
        else:
            await self._save_states(ctx)
            await self._finish(execution_id, ExecutionStatus.SUCCESS)

    def _context(
        self, execution: Execution, owner_id: UUID, telegram_credentials: list[UUID]
    ) -> RunContext:
        """Context of a run: its data and the clients bound to its owner."""
        return RunContext(
            execution,
            owner_id,
            self._secrets,
            self._bots,
            self._telegram_client,
            self._sheets,
            self._openrouter,
            self._ai_quota,
            self._ai_usage,
            self._limiter,
            telegram_credentials,
            self._values,
            self._accounts,
            self._http,
            self._mail,
            self._peers,
            self._explorers,
            self._node_states,
            self._browser,
            self._shots,
            self._starter,
            self._automations,
        )

    async def remind(self, wait: Wait) -> None:
        """«Если нет ответа — напомнить» of a waiting node (``workers/wait_reminders.py``).

        The run stays paused: the block sends its reminder with the context of the run (the
        trigger of the run, the bots of its owner).

        Raises:
            BlockError: The settings or the bot are wrong, or Telegram is unavailable.
        """
        block = self._registry.get(wait.block_type, wait.block_version)
        if not isinstance(block, WaitBlock):
            return  # unknown block: the deadline resolves the wait
        try:
            execution = await self._executions.get(wait.execution_id)
        except EmptyResult:
            return  # the run is deleted with its wait
        credentials = [wait.credential_id] if wait.credential_id is not None else []
        ctx = self._context(execution, wait.owner_id, credentials)
        ctx.node_id = wait.node_id
        async with asyncio.timeout(block.timeout):
            await block.remind(block.parse_settings(wait.settings), ctx)

    async def _drop_shots(self, execution_id: UUID) -> None:
        """Delete the screenshots of a finished run; a Redis failure leaves them to the TTL."""
        try:
            await self._shots.drop(execution_id)
        except Exception:  # boundary: the result of the run is already saved
            logger.warning(
                "Screenshots of a run are left to their TTL.",
                extra={"context": {"execution_id": str(execution_id)}},
                exc_info=True,
            )

    async def _save_states(self, ctx: RunContext) -> None:
        """Save the new states of nodes: after success or a pause, not after a failure or a test."""
        if ctx.pending_states and not ctx.is_test:
            await self._node_states.save(ctx.automation_id, ctx.pending_states)

    async def _start(
        self, execution_id: UUID, context: dict[str, Any]
    ) -> tuple[Execution, Graph, UUID] | None:
        """Read the run and its graph and mark it ``running``.

        Args:
            execution_id: Run.
            context: Context for logs; ``automation_id`` is added.

        Returns:
            The run, its graph and the owner; ``None`` if there is nothing to run.
        """
        try:
            execution = await self._executions.get(execution_id)
        except EmptyResult:
            logger.warning("Run is not found, the task is dropped.", extra={"context": context})
            return None
        context["automation_id"] = str(execution.automation_id)
        if execution.status in (ExecutionStatus.SUCCESS, ExecutionStatus.FAILED):
            logger.info("Run is already finished: repeated delivery.", extra={"context": context})
            return None

        try:
            graph, owner_id = await self._load(execution)
        except EmptyResult:
            await self._finish(
                execution_id, ExecutionStatus.FAILED, "Автоматизация или её версия не найдена"
            )
            return None
        if execution.status == ExecutionStatus.QUEUED and await self._over_limit(owner_id):
            logger.info("User has too many runs, the run waits.", extra={"context": context})
            await asyncio.sleep(POSTPONE)
            await self._runs.publish(RunMessage(execution_id=execution_id))
            return None
        try:
            await self._executions.mark_running(execution_id)
        except EmptyResult:
            logger.info("Run was finished in between.", extra={"context": context})
            return None
        logger.info("Run started.", extra={"context": context})
        return execution, graph, owner_id

    def _telegram_credentials(self, graph: Graph) -> list[UUID]:
        """Bots and accounts used by the nodes of the schema, the trigger's first (no repeats)."""
        found: list[UUID] = []
        ordered = sorted(
            graph.nodes, key=lambda n: not self._registry.is_trigger(n.type, n.version)
        )
        for node in ordered:
            block = self._registry.get(node.type, node.version)
            if block is None:
                continue
            for field, credential_type in block.credential_field_types().items():
                if credential_type is None or not overlaps(credential_type, TELEGRAM_CREDENTIAL):
                    continue
                try:
                    credential_id = UUID(str(node.settings.get(field)))
                except ValueError:
                    continue  # empty or a template
                if credential_id not in found:
                    found.append(credential_id)
        return found

    async def _over_limit(self, owner_id: UUID) -> bool:
        """The owner already has ``EXECUTOR__USER_MAX_RUNNING`` runs being executed."""
        running = await self._executions.count_running(owner_id)
        return running >= settings.EXECUTOR.USER_MAX_RUNNING

    async def _keep_lock(self, execution_id: UUID) -> None:
        """Extend the run lock before a step; take it again if Redis lost it.

        Raises:
            _LockLost: Another instance holds the run now.
        """
        key, ttl = run_lock_key(execution_id), run_lock_ttl_ms()
        if self._lock is not None and await self._locks.extend(key, self._lock, ttl):
            return
        self._lock = await self._locks.acquire(key, ttl)
        if self._lock is None:
            raise _LockLost

    # ── graph ──

    async def _load(self, execution: Execution) -> tuple[Graph, UUID]:
        """Graph of the run (draft snapshot or published version) and the owner.

        Raises:
            EmptyResult: The automation is deleted or the version is missing.
        """
        automation = await self._automations.get(execution.automation_id, None)
        if execution.version is None:
            raw = execution.draft_graph or {}
        else:
            version = await self._automations.get_version(
                execution.automation_id, None, execution.version
            )
            raw = version.graph
        # Секреты и лимиты групповой автоматизации — владельца группы.
        return Graph.model_validate(raw), automation.secrets_owner_id or automation.owner_id

    def _fired(self, graph: Graph, execution: Execution) -> str | None:
        """Trigger node the run starts from: saved by the trigger, else the first trigger."""
        if execution.trigger_node_id is not None:
            return execution.trigger_node_id
        found = self._trigger_ids(graph)
        return found[0] if found else None

    def _trigger_ids(self, graph: Graph) -> list[str]:
        """Trigger nodes of the schema in its order."""
        return [n.id for n in graph.nodes if self._registry.is_trigger(n.type, n.version)]

    async def _walk(
        self, graph: Graph, ctx: RunContext, context: dict[str, Any], fired: str | None
    ) -> None:
        """Run the nodes in topological order.

        Of several triggers only ``fired`` runs; the others and their branches are skipped.

        Raises:
            _StepFailed: A step failed; the run stops.
        """
        done = {
            step.node_id: step
            for step in await self._executions.list_steps(ctx.execution_id)
            if step.status != StepStatus.FAILED
        }
        incoming: dict[str, list[Edge]] = {node.id: [] for node in graph.nodes}
        for edge in graph.edges:
            if edge.target in incoming:
                incoming[edge.target].append(edge)

        outputs: dict[str, Any] = {}  # node id → output (JSON), for templates
        ports: dict[str, str | None] = {}  # node id → port it went on through; None — skipped
        stopped = False  # «Завершить» ran: the steps left are skipped
        for node in self._order(graph):
            await self._keep_lock(ctx.execution_id)
            started_at, started = datetime.now(UTC), monotonic()
            block = self._registry.get(node.type, node.version)
            if block is None:
                message = f"Неизвестный блок {node.type} (версия {node.version})"
                await self._save_step(
                    ctx, node, StepStatus.FAILED, started_at, started, error=message
                )
                raise _StepFailed(message)

            previous = done.get(node.id)
            waiting = previous is not None and previous.status == StepStatus.WAITING
            if waiting and isinstance(block, WaitBlock):
                # The wait is not resolved yet (or the pause was cut by a crash): pause again.
                await self._pause(node, block, outputs, ctx, context, first=False)
            if previous is not None:  # saved before a redelivery
                ports[node.id] = previous.port if previous.status == StepStatus.SUCCESS else None
                if previous.status == StepStatus.SUCCESS:
                    outputs[node.id] = previous.output or {}
                stopped = stopped or previous.port == STOP_PORT
                continue

            is_trigger = self._registry.is_trigger(node.type, node.version)
            # After «Завершить» every step left is skipped, even in other branches.
            active = not stopped and (
                (is_trigger and node.id == fired)
                or any(ports.get(edge.source) == edge.source_port for edge in incoming[node.id])
            )
            if not active:
                await self._save_step(ctx, node, StepStatus.SKIPPED, started_at, started)
                ports[node.id] = None
                continue

            if isinstance(block, WaitBlock):
                await self._pause(node, block, outputs, ctx, context)
            result = await self._run_step(node, block, outputs, ctx, context)
            outputs[node.id] = result.output.model_dump(mode="json", by_alias=True)
            ports[node.id] = result.port
            stopped = result.port == STOP_PORT

    @staticmethod
    def _order(graph: Graph) -> list[Node]:
        """Nodes in topological order (Kahn), ties in the order of the schema.

        Raises:
            _StepFailed: The graph has a cycle (publication does not let it through).
        """
        nodes = {node.id: node for node in graph.nodes}
        in_degree = {node_id: 0 for node_id in nodes}
        children: dict[str, list[str]] = {node_id: [] for node_id in nodes}
        for edge in graph.edges:
            if edge.source in nodes and edge.target in nodes:
                in_degree[edge.target] += 1
                children[edge.source].append(edge.target)
        ready = deque(node.id for node in graph.nodes if in_degree[node.id] == 0)
        order: list[Node] = []
        while ready:
            node_id = ready.popleft()
            order.append(nodes[node_id])
            for child in children[node_id]:
                in_degree[child] -= 1
                if in_degree[child] == 0:
                    ready.append(child)
        if len(order) != len(nodes):
            raise _StepFailed("Схема содержит цикл")
        return order

    # ── steps ──

    async def _run_step(
        self,
        node: Node,
        block: AnyBlock,
        outputs: dict[str, Any],
        ctx: RunContext,
        context: dict[str, Any],
    ) -> BlockResult[BlockOutput]:
        """Substitute templates, check settings, call the block and save the step.

        Raises:
            _StepFailed: The step failed; the step is saved as ``failed``.
        """
        started_at, started = datetime.now(UTC), monotonic()
        node_context = {**context, "node_id": node.id, "block_type": node.type}
        try:
            rendered: dict[str, Any] = self._render(node, block, outputs)
            parsed = block.parse_settings(rendered)
        except FatalError as error:
            await self._save_step(
                ctx, node, StepStatus.FAILED, started_at, started, error=error.message
            )
            raise _StepFailed(self._failure(node, block, error.message)) from error

        try:
            result, attempts = await self._call(block, parsed, ctx, node_context)
        except _CallFailed as failure:
            await self._save_step(
                ctx,
                node,
                StepStatus.FAILED,
                started_at,
                started,
                input_=block.history_input(rendered),
                error=failure.message,
                attempts=failure.attempts,
            )
            raise _StepFailed(self._failure(node, block, failure.message)) from failure
        except Exception as error:  # boundary: a bug in a block must not stop the executor
            logger.exception("Block failed unexpectedly.", extra={"context": node_context})
            await self._save_step(
                ctx,
                node,
                StepStatus.FAILED,
                started_at,
                started,
                input_=block.history_input(rendered),
                error=_INTERNAL_STEP_ERROR,
            )
            raise _StepFailed(self._failure(node, block, _INTERNAL_STEP_ERROR)) from error

        await self._save_step(
            ctx,
            node,
            StepStatus.SUCCESS,
            started_at,
            started,
            port=result.port,
            input_=block.history_input(rendered),
            output=result.output.model_dump(mode="json", by_alias=True),
            attempts=attempts,
        )
        return result

    async def _pause(
        self,
        node: Node,
        block: WaitBlock[Any, Any],
        outputs: dict[str, Any],
        ctx: RunContext,
        context: dict[str, Any],
        first: bool = True,
    ) -> None:
        """Pause the run at a waiting node: the step and the run become ``waiting``.

        Args:
            first: The node pauses for the first time: :meth:`WaitBlock.start` is called
                (a run picked up again does not send «Вопрос с кнопками» twice).

        Raises:
            _Paused: Always, after the wait is saved.
            _StepFailed: Settings or the bot of the node are wrong.
        """
        started_at, started = datetime.now(UTC), monotonic()
        rendered: dict[str, Any] = {}
        try:
            rendered = self._render(node, block, outputs)
            if block.wait_key_setting:
                rendered[block.wait_key_setting] = f"{ctx.execution_id}:{node.id}"
            parsed = block.parse_settings(rendered)
            if first:
                await block.start(parsed, ctx)
            wait = await block.wait_for(parsed, ctx)
        except FatalError as error:
            await self._save_step(
                ctx,
                node,
                StepStatus.FAILED,
                started_at,
                started,
                input_=rendered or None,
                error=error.message,
            )
            raise _StepFailed(self._failure(node, block, error.message)) from error
        await self._save_step(ctx, node, StepStatus.WAITING, started_at, started, input_=rendered)
        await self._waits.pause(
            CreateWaitCommand(
                execution_id=ctx.execution_id,
                node_id=node.id,
                block_type=node.type,
                block_version=node.version,
                settings=rendered,
                kind=wait.kind.value,
                credential_id=wait.credential_id,
                owner_id=ctx.owner_id,
                deadline=started_at + min(wait.timeout, MAX_WAIT),
                **self._checks(wait, started_at),
            )
        )
        logger.info(
            "Run paused at a waiting node.",
            extra={"context": {**context, "node_id": node.id, "kind": wait.kind.value}},
        )
        raise _Paused

    @staticmethod
    def _checks(wait: WaitFor, started_at: datetime) -> dict[str, Any]:
        """When a wait is looked at before its deadline: a poll — at once and every
        ``check_every``; reminders — every ``remind_every`` (TZ-controls, этап 6).
        """
        if wait.check_every is not None:
            # A poll is checked at once: what it waits for may be there already.
            return {
                "next_check_at": started_at,
                "check_every_s": int(wait.check_every.total_seconds()),
            }
        if wait.remind_every is not None and wait.remind_times > 0:
            return {
                "next_check_at": started_at + wait.remind_every,
                "check_every_s": int(wait.remind_every.total_seconds()),
                "reminders_left": wait.remind_times,
            }
        return {}

    @staticmethod
    def _render(node: Node, block: AnyBlock, outputs: dict[str, Any]) -> dict[str, Any]:
        """Settings of a node with templates of earlier nodes substituted.

        Fields of ``{{ item.… }}`` keep those templates for the block («Текст по списку»).

        Raises:
            FatalError: A template refers to a missing node or field.
        """
        return {
            name: render(
                value, outputs, ITEM_REFS if name in block.item_template_fields else frozenset()
            )
            for name, value in node.settings.items()
        }

    @staticmethod
    async def _call(
        block: AnyBlock, parsed: Any, ctx: RunContext, node_context: dict[str, Any]
    ) -> tuple[BlockResult[BlockOutput], int]:
        """Call the block with its timeout and retries after temporary errors.

        Args:
            block: Block of the node.
            parsed: Settings of the node after templates (``block.Settings``).
            ctx: Context of the run.
            node_context: Context for logs.

        Returns:
            Result of the block and the number of attempts.

        Raises:
            _CallFailed: Permanent error, or temporary errors used up all attempts.
        """
        policy = block.retry
        ctx.node_id = str(node_context.get("node_id", ""))
        attempt = 0
        while True:
            attempt += 1
            pause: float | None
            try:
                async with asyncio.timeout(block.timeout):
                    result: BlockResult[BlockOutput] = await block.run(parsed, ctx)
                return result, attempt
            except FatalError as error:
                raise _CallFailed(error.message, attempt) from error
            except RetryableError as error:
                message, pause = error.message, error.retry_after
            except TimeoutError:
                message, pause = f"Блок не ответил за {block.timeout:g} с", None

            if attempt >= policy.max_attempts:
                raise _CallFailed(f"{message} (попыток: {attempt})", attempt)
            if pause is None:
                pause = policy.backoff[min(attempt - 1, len(policy.backoff) - 1)]
            if pause > MAX_RETRY_PAUSE:
                # Отложенные повторы через RabbitMQ — после MVP (Р15).
                raise _CallFailed(f"{message}: повторить можно через {pause:g} с", attempt)
            logger.info(
                "Step will be retried.",
                extra={
                    "context": {
                        **node_context,
                        "attempt": attempt,
                        "pause": pause,
                        "error": message,
                    }
                },
            )
            await asyncio.sleep(pause)

    async def _save_step(
        self,
        ctx: RunContext,
        node: Node,
        status: StepStatus,
        started_at: datetime,
        started: float,
        *,
        port: str | None = None,
        input_: dict[str, Any] | None = None,
        output: dict[str, Any] | None = None,
        error: str | None = None,
        attempts: int = 1,
    ) -> None:
        """Save the step of a node (overwrites it after a redelivery)."""
        self._metrics.step(node.type, str(status), monotonic() - started)
        await self._executions.save_step(
            SaveStepCommand(
                execution_id=ctx.execution_id,
                node_id=node.id,
                block_type=node.type,
                status=status,
                port=port,
                input=input_,
                output=output,
                error=error,
                attempts=max(attempts, 1),
                started_at=started_at,
                duration_ms=int((monotonic() - started) * 1000),
                summary=None if ctx.is_test else self._summary(node, input_, output),
            )
        )

    def _summary(
        self, node: Node, input_: dict[str, Any] | None, output: dict[str, Any] | None
    ) -> dict[str, Any] | None:
        """What the history keeps of a step when the run is finished (``finish`` puts it).

        The settings as saved (templates, not their values) and the summary of the output
        (:meth:`Block.history_output`); the data of the run itself are not kept.
        """
        if input_ is None and output is None:
            return None
        block = self._registry.get(node.type, node.version)
        if block is None:
            return None
        summary: dict[str, Any] = {}
        if input_ is not None:
            summary["input"] = block.history_input(dict(node.settings))
        if output is not None:
            summary["output"] = block.history_output(output)
        if isinstance(block, TriggerBlock):
            summary["trigger"] = True
        return summary

    @staticmethod
    def _failure(node: Node, block: AnyBlock, message: str) -> str:
        """Error of the run for the user."""
        return f"Шаг «{node.title or block.title}» ({node.id}): {message}"

    async def _finish(
        self, execution_id: UUID, status: ExecutionStatus, error: str | None = None
    ) -> None:
        """Save the result of the run; a run finished in between is left as is.

        Screenshots of the run are deleted in any case: nothing uses them any more.
        """
        try:
            await self._executions.finish(execution_id, status, error)
        except EmptyResult:
            return
        finally:
            await self._drop_shots(execution_id)
        self._metrics.run_finished(str(status))
        logger.info(
            "Run finished.",
            extra={
                "context": {"execution_id": str(execution_id), "status": status, "error": error}
            },
        )
