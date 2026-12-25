"""Service layer."""

from dishka import Provider, Scope, provide

from allautimize.application.blocks.graph import GraphValidator
from allautimize.application.blocks.registry import BlockRegistry, default_registry
from allautimize.application.collab.signals import CollabSignals
from allautimize.application.services.access import AccessService
from allautimize.application.services.ai import AiService
from allautimize.application.services.archive import ArchiveService
from allautimize.application.services.assistant import AssistantService
from allautimize.application.services.automations import AutomationService
from allautimize.application.services.avatars import AvatarService
from allautimize.application.services.blocks import BlockService
from allautimize.application.services.credential_types import (
    CredentialTypeRegistry,
    default_credential_types,
)
from allautimize.application.services.credentials import CredentialService
from allautimize.application.services.dashboard import DashboardService
from allautimize.application.services.executions import ExecutionService
from allautimize.application.services.groups import GroupService
from allautimize.application.services.health import HealthService
from allautimize.application.services.system_check import SystemCheckService
from allautimize.application.services.telegram_login import TelegramLoginService
from allautimize.application.services.templates import TemplateService

__all__ = ["ServiceProvider"]


class ServiceProvider(Provider):
    """Provider for services.

    The registry of blocks and the graph validator are here, not in ``blocks``:
    the blocks layer does not know about dishka (CLAUDE.md §5).
    """

    health_service = provide(HealthService, scope=Scope.REQUEST)
    system_check_service = provide(SystemCheckService, scope=Scope.REQUEST)
    graph_validator = provide(GraphValidator, scope=Scope.APP)
    block_service = provide(BlockService, scope=Scope.REQUEST)
    automation_service = provide(AutomationService, scope=Scope.REQUEST)
    execution_service = provide(ExecutionService, scope=Scope.REQUEST)
    credential_service = provide(CredentialService, scope=Scope.REQUEST)
    avatar_service = provide(AvatarService, scope=Scope.APP)
    ai_service = provide(AiService, scope=Scope.REQUEST)
    archive_service = provide(ArchiveService, scope=Scope.REQUEST)
    assistant_service = provide(AssistantService, scope=Scope.REQUEST)
    access_service = provide(AccessService, scope=Scope.REQUEST)
    group_service = provide(GroupService, scope=Scope.REQUEST)
    dashboard_service = provide(DashboardService, scope=Scope.REQUEST)
    template_service = provide(TemplateService, scope=Scope.REQUEST)
    telegram_login_service = provide(TelegramLoginService, scope=Scope.REQUEST)
    collab_signals = provide(CollabSignals, scope=Scope.REQUEST)

    @provide(scope=Scope.APP)
    def get_block_registry(self) -> BlockRegistry:
        """All blocks of the project, one registry per process."""
        return default_registry()

    @provide(scope=Scope.APP)
    def get_credential_types(self) -> CredentialTypeRegistry:
        """All types of credentials of the project."""
        return default_credential_types()
