"""Шаблон по ссылке (ТЗ «удобство», этап 6): поделиться схемой без подключений, создать копию."""

import secrets
from uuid import UUID

from allautimize.application.blocks.graph import GraphValidator
from allautimize.application.models.app.graph import Graph
from allautimize.application.models.db.automations import Automation, CreateAutomationCommand
from allautimize.application.models.db.users import User
from allautimize.application.repositories.postgresql.automations import AutomationRepository
from allautimize.application.repositories.postgresql.templates import (
    SharedTemplate,
    TemplateRepository,
)
from allautimize.application.services.access import AccessService, Need

__all__ = ["TemplateService"]


class TemplateService:
    """Ссылки на шаблоны: создать, показать, отключить, скопировать."""

    def __init__(
        self,
        access: AccessService,
        automations: AutomationRepository,
        templates: TemplateRepository,
        validator: GraphValidator,
    ) -> None:
        """Init."""
        self._access = access
        self._automations = automations
        self._templates = templates
        self._validator = validator

    async def share(self, user: User, automation_id: UUID) -> SharedTemplate:
        """Ссылка на снимок текущего черновика без подключений (повторно — обновить снимок).

        Raises:
            EmptyResult: Автоматизация не видна (404).
            ForbiddenError: Наблюдатель (403).
        """
        await self._access.automation(user, automation_id, Need.EDIT)
        return await self._templates.share(automation_id, user.id, secrets.token_urlsafe(9))

    async def link(self, user: User, automation_id: UUID) -> SharedTemplate | None:
        """Действующая ссылка автоматизации."""
        await self._access.automation(user, automation_id, Need.READ)
        return await self._templates.for_automation(automation_id)

    async def revoke(self, user: User, automation_id: UUID) -> None:
        """Отключить ссылку (владелец или редактор)."""
        await self._access.automation(user, automation_id, Need.EDIT)
        await self._templates.revoke(automation_id)

    async def preview(self, token: str) -> tuple[SharedTemplate, list[str]]:
        """Шаблон и типы подключений, которые понадобятся (по блокам схемы).

        Raises:
            EmptyResult: Ссылка не работает (404).
        """
        template = await self._templates.get(token)
        graph = Graph.model_validate(template.graph)
        needs: list[str] = []
        for node in graph.nodes:
            block = self._validator.registry.get(node.type, node.version)
            for kind in block.credential_field_types().values() if block is not None else []:
                if kind and kind not in needs:
                    needs.append(kind)
        return template, needs

    async def copy(self, user: User, token: str, group_id: UUID | None) -> Automation:
        """Копия шаблона в личном пространстве или в группе (там — владелец или редактор).

        Raises:
            EmptyResult: Ссылка не работает или человек не в группе (404).
            ForbiddenError: В группе он наблюдатель (403).
        """
        template = await self._templates.get(token)
        role = "owner"
        if group_id is not None:
            role = str((await self._access.group(user, group_id, Need.EDIT)).my_role)
        created = await self._automations.create(
            CreateAutomationCommand(
                owner_id=user.id,
                name=template.name[:200],
                description=template.description,
                group_id=group_id,
            )
        )
        await self._automations.save_collab_draft(created.id, template.graph)
        await self._templates.count_copy(token)
        row = await self._automations.get(created.id, None)
        return row.model_copy(update={"my_role": role})
