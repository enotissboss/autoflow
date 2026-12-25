"""Archive of schemas: what is left of deleted automations (ТЗ «многопользовательский режим»).

Only admins see it. A schema can be returned to its owner as a new switched-off automation
(without history and credentials) or deleted for good; both go to the journal.
"""

from uuid import UUID

from allautimize.application.models.db.archive import (
    AddAuditCommand,
    ArchivedSchema,
    ArchivedSchemaDetail,
)
from allautimize.application.models.db.automations import Automation, CreateAutomationCommand
from allautimize.application.models.db.users import User
from allautimize.application.repositories.postgresql.archive import (
    ArchiveRepository,
    AuditRepository,
)
from allautimize.application.repositories.postgresql.automations import AutomationRepository
from allautimize.core.logger import get_logger
from allautimize.core.models.exceptions.base import ConflictError

__all__ = ["ArchiveService", "OwnerGoneError"]

logger = get_logger(__name__)


class OwnerGoneError(ConflictError):
    """The owner of the schema was deleted: there is nobody to return it to."""

    message = "Владельца схемы больше нет — вернуть некому."


class ArchiveService:
    """Admin actions with the schema archive."""

    def __init__(
        self,
        archive: ArchiveRepository,
        audit: AuditRepository,
        automations: AutomationRepository,
    ) -> None:
        """Init service.

        Args:
            archive: Archive repository.
            audit: Journal repository.
            automations: Automations repository (to return a schema).
        """
        self._archive = archive
        self._audit = audit
        self._automations = automations

    async def list_page(
        self, search: str | None, limit: int, offset: int
    ) -> tuple[list[ArchivedSchema], int]:
        """Recently deleted first."""
        return await self._archive.list_page(search, limit, offset)

    async def get(self, archive_id: UUID) -> ArchivedSchemaDetail:
        """A record with its schema (read only)."""
        return await self._archive.get(archive_id)

    async def restore(self, admin: User, archive_id: UUID) -> Automation:
        """Return the schema to its owner as a new switched-off automation.

        Raises:
            EmptyResult: No such record (404).
            OwnerGoneError: The owner was deleted (409).
        """
        record = await self._archive.get(archive_id)
        if record.owner_id is None:
            raise OwnerGoneError
        created = await self._automations.create(
            CreateAutomationCommand(
                owner_id=record.owner_id, name=record.name, description=record.description
            )
        )
        restored = await self._automations.save_draft(created.id, None, record.graph, 0)
        await self._audit.add(
            AddAuditCommand(
                actor_id=admin.id,
                action="archive.restore",
                object_type="schema_archive",
                object_id=str(archive_id),
                details={"name": record.name, "automation_id": str(created.id)},
            )
        )
        logger.info(
            "Archived schema restored.",
            extra={"context": {"archive_id": str(archive_id), "automation_id": str(created.id)}},
        )
        return restored

    async def delete(self, admin: User, archive_id: UUID) -> None:
        """Delete a record for good (written to the journal).

        Raises:
            EmptyResult: No such record (404).
        """
        record = await self._archive.get(archive_id)
        await self._archive.remove(archive_id)
        await self._audit.add(
            AddAuditCommand(
                actor_id=admin.id,
                action="archive.delete",
                object_type="schema_archive",
                object_id=str(archive_id),
                details={"name": record.name, "owner": record.owner_name},
            )
        )
