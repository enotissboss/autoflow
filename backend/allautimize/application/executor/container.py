"""DI of the executor: objects only the executor process needs."""

from dishka import AsyncContainer, Provider, Scope, provide

from allautimize.application.blocks.graph import GraphValidator
from allautimize.application.clients.bot import TelegramBotClient, TelegramBots
from allautimize.application.clients.mail import MailClient
from allautimize.application.clients.telegram_user import TelegramAccounts
from allautimize.application.executor.browser import BrowserClient
from allautimize.application.executor.context import CredentialSecrets
from allautimize.application.executor.engine import Engine
from allautimize.application.executor.explorers import ExplorerClients
from allautimize.application.executor.metrics import ExecutorMetrics
from allautimize.application.executor.run_starter import RunStarter
from allautimize.application.executor.trigger_manager import TriggerManager
from allautimize.application.executor.wait_resolver import WaitResolver
from allautimize.application.executor.workers.base import BaseWorker
from allautimize.application.executor.workers.cleanup import CleanupWorker
from allautimize.application.executor.workers.email_listener import EmailListener
from allautimize.application.executor.workers.reconciler import Reconciler
from allautimize.application.executor.workers.scheduler import ScheduleWorker
from allautimize.application.executor.workers.telegram_listener import TelegramListener
from allautimize.application.executor.workers.wait_polls import WaitPollWorker
from allautimize.application.executor.workers.wait_reminders import WaitReminderWorker
from allautimize.application.executor.workers.wait_timeouts import WaitTimeoutWorker

__all__ = ["ExecutorProvider"]


class ExecutorProvider(Provider):
    """Provider of the executor.

    ``Engine``, ``RunStarter``, ``WaitResolver``, ``CredentialSecrets`` are ``Scope.REQUEST``: they
    use the repositories of a task or of a worker iteration. ``TriggerManager`` and the workers
    are ``Scope.APP``: one index and one loop of each worker per process.
    """

    engine = provide(Engine, scope=Scope.REQUEST)
    run_starter = provide(RunStarter, scope=Scope.REQUEST)
    credential_secrets = provide(CredentialSecrets, scope=Scope.REQUEST)
    wait_resolver = provide(WaitResolver, scope=Scope.REQUEST)
    metrics = provide(ExecutorMetrics, scope=Scope.APP)
    explorer_clients = provide(ExplorerClients, scope=Scope.APP)
    browser_client = provide(BrowserClient, scope=Scope.APP)

    @provide(scope=Scope.APP)
    def get_trigger_manager(self, validator: GraphValidator) -> TriggerManager:
        """Index of the switched-on automations."""
        return TriggerManager(validator)

    @provide(scope=Scope.APP)
    def get_reconciler(
        self, container: AsyncContainer, manager: TriggerManager, metrics: ExecutorMetrics
    ) -> Reconciler:
        """Reconcile of the index with the database."""
        return Reconciler(container, manager, metrics)

    @provide(scope=Scope.APP)
    def get_workers(
        self,
        container: AsyncContainer,
        manager: TriggerManager,
        reconciler: Reconciler,
        bots: TelegramBots,
        client: TelegramBotClient,
        accounts: TelegramAccounts,
        mail: MailClient,
        metrics: ExecutorMetrics,
    ) -> list[BaseWorker]:
        """Workers in the order of start: reconcile, scheduler, Telegram, mail, waits, polls,
        reminders, cleanup."""
        return [
            reconciler,
            ScheduleWorker(container, manager),
            TelegramListener(container, manager, bots, client, metrics, accounts),
            EmailListener(container, manager, mail),
            WaitTimeoutWorker(container),
            WaitPollWorker(container),
            WaitReminderWorker(container),
            CleanupWorker(container),
        ]
