"""PostgreSQL repository container."""

from contextlib import AbstractAsyncContextManager
from typing import Callable

import asyncpg
from dishka import Provider, Scope, provide

from allautimize.application.repositories.postgresql.ai_usage import AiUsageRepository
from allautimize.application.repositories.postgresql.archive import (
    ArchiveRepository,
    AuditRepository,
)
from allautimize.application.repositories.postgresql.assistant import AssistantRepository
from allautimize.application.repositories.postgresql.automations import AutomationRepository
from allautimize.application.repositories.postgresql.base_repository import BaseRepository
from allautimize.application.repositories.postgresql.credentials import CredentialRepository
from allautimize.application.repositories.postgresql.dashboard import DashboardRepository
from allautimize.application.repositories.postgresql.executions import ExecutionRepository
from allautimize.application.repositories.postgresql.groups import GroupRepository
from allautimize.application.repositories.postgresql.node_states import NodeStateRepository
from allautimize.application.repositories.postgresql.telegram_peers import TelegramPeerRepository
from allautimize.application.repositories.postgresql.templates import TemplateRepository
from allautimize.application.repositories.postgresql.transfer_claims import TransferClaimRepository
from allautimize.application.repositories.postgresql.users import UserRepository
from allautimize.application.repositories.postgresql.values import ValuesRepository
from allautimize.application.repositories.postgresql.waits import WaitRepository

#: Factory of a connection from the pool for the current request.
ConnectionFactory = Callable[[], AbstractAsyncContextManager[asyncpg.Connection]]


class PostgreSQLRepositoryProvider(Provider):
    """PostgreSQL repository provider."""

    @provide(scope=Scope.REQUEST)
    async def get_base_repository(self, factory: ConnectionFactory) -> BaseRepository:
        """Provide Base repository."""
        return BaseRepository(session_factory=factory)

    @provide(scope=Scope.REQUEST)
    async def get_user_repository(self, factory: ConnectionFactory) -> UserRepository:
        """Provide users repository."""
        return UserRepository(session_factory=factory)

    @provide(scope=Scope.REQUEST)
    async def get_automation_repository(self, factory: ConnectionFactory) -> AutomationRepository:
        """Provide automations repository."""
        return AutomationRepository(session_factory=factory)

    @provide(scope=Scope.REQUEST)
    async def get_credential_repository(self, factory: ConnectionFactory) -> CredentialRepository:
        """Provide credentials repository."""
        return CredentialRepository(session_factory=factory)

    @provide(scope=Scope.REQUEST)
    async def get_execution_repository(self, factory: ConnectionFactory) -> ExecutionRepository:
        """Provide executions repository."""
        return ExecutionRepository(session_factory=factory)

    @provide(scope=Scope.REQUEST)
    async def get_wait_repository(self, factory: ConnectionFactory) -> WaitRepository:
        """Provide waits repository."""
        return WaitRepository(session_factory=factory)

    @provide(scope=Scope.REQUEST)
    async def get_values_repository(self, factory: ConnectionFactory) -> ValuesRepository:
        """Provide repository of automation values (blocks «Запомнить / Взять значение»)."""
        return ValuesRepository(session_factory=factory)

    @provide(scope=Scope.REQUEST)
    async def get_node_state_repository(self, factory: ConnectionFactory) -> NodeStateRepository:
        """Provide repository of states of nodes between runs («Крипто»)."""
        return NodeStateRepository(session_factory=factory)

    @provide(scope=Scope.REQUEST)
    async def get_transfer_claim_repository(
        self, factory: ConnectionFactory
    ) -> TransferClaimRepository:
        """Provide repository of transfers counted by «Ждать перевод»."""
        return TransferClaimRepository(session_factory=factory)

    @provide(scope=Scope.REQUEST)
    async def get_telegram_peer_repository(
        self, factory: ConnectionFactory
    ) -> TelegramPeerRepository:
        """Provide repository of people the bots and accounts saw."""
        return TelegramPeerRepository(session_factory=factory)

    @provide(scope=Scope.REQUEST)
    async def get_ai_usage_repository(self, factory: ConnectionFactory) -> AiUsageRepository:
        """Provide AI spending repository."""
        return AiUsageRepository(session_factory=factory)

    @provide(scope=Scope.REQUEST)
    async def get_template_repository(self, factory: ConnectionFactory) -> TemplateRepository:
        """Provide shared templates."""
        return TemplateRepository(session_factory=factory)

    @provide(scope=Scope.REQUEST)
    async def get_dashboard_repository(self, factory: ConnectionFactory) -> DashboardRepository:
        """Provide dashboard summaries."""
        return DashboardRepository(session_factory=factory)

    @provide(scope=Scope.REQUEST)
    async def get_assistant_repository(self, factory: ConnectionFactory) -> AssistantRepository:
        """Provide chats of «Помощь ИИ»."""
        return AssistantRepository(session_factory=factory)

    @provide(scope=Scope.REQUEST)
    async def get_archive_repository(self, factory: ConnectionFactory) -> ArchiveRepository:
        """Provide schema archive repository."""
        return ArchiveRepository(session_factory=factory)

    @provide(scope=Scope.REQUEST)
    async def get_audit_repository(self, factory: ConnectionFactory) -> AuditRepository:
        """Provide journal repository."""
        return AuditRepository(session_factory=factory)

    @provide(scope=Scope.REQUEST)
    async def get_group_repository(self, factory: ConnectionFactory) -> GroupRepository:
        """Provide groups repository."""
        return GroupRepository(session_factory=factory)
