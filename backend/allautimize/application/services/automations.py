"""Automations: drafts, publication of versions, switching on and off, test runs.

The API changes the database and tells the executor through RabbitMQ (CLAUDE.md §3).
The database is the source of truth: if a message is lost (RabbitMQ is down), the
reconcile of the executor picks the change up (stage 8).
"""

from typing import Any
from uuid import UUID

from pydantic import ValidationError

from allautimize.application.blocks.base import validation_message
from allautimize.application.blocks.credential_kinds import fits
from allautimize.application.blocks.graph import CredentialRef, GraphIssue, GraphValidator
from allautimize.application.clients.login_bot import LoginBotNotifier
from allautimize.application.collab.signals import CollabSignals, get_hub
from allautimize.application.models.app.graph import Graph
from allautimize.application.models.db.archive import AddAuditCommand
from allautimize.application.models.db.automations import (
    Automation,
    AutomationStatus,
    AutomationVersionDetail,
    CreateAutomationCommand,
)
from allautimize.application.models.db.executions import CreateExecutionCommand, LastExecution
from allautimize.application.models.db.users import User, sees_all
from allautimize.application.models.messages.control import ControlEvent, ControlMessage
from allautimize.application.models.messages.runs import RunMessage
from allautimize.application.repositories.postgresql.archive import AuditRepository
from allautimize.application.repositories.postgresql.automations import (
    ActiveAutomationDeleteError,
    AutomationRepository,
)
from allautimize.application.repositories.postgresql.credentials import CredentialRepository
from allautimize.application.repositories.postgresql.executions import ExecutionRepository
from allautimize.application.repositories.postgresql.groups import GroupRepository
from allautimize.application.repositories.postgresql.users import UserRepository
from allautimize.application.repositories.rabbitmq.publishers import ControlPublisher, RunPublisher
from allautimize.application.services.access import AccessService, Need
from allautimize.application.services.credential_types import CredentialTypeRegistry
from allautimize.core.logger import get_logger
from allautimize.core.models.exceptions.base import ConflictError, ValidationFailedError

__all__ = [
    "AutomationService",
    "ActiveAutomationDeleteError",
    "NoPublishedVersionError",
    "GRAPH_ERROR_MESSAGE",
]

logger = get_logger(__name__)

#: str: Message of 422 with errors of a schema.
GRAPH_ERROR_MESSAGE = "Схема содержит ошибки."

#: dict[str, str]: Что сделал админ — для сообщения владельцу.
_ADMIN_ACTIONS = {
    "draft": "изменил(а) схему",
    "update": "переименовал(а)",
    "publish": "опубликовал(а)",
    "activate": "включил(а)",
    "deactivate": "выключил(а)",
    "delete": "удалил(а) (схема — в архиве)",
}

#: Automation with its last run.
AutomationWithLast = tuple[Automation, LastExecution | None]


class NoPublishedVersionError(ConflictError):
    """Nothing to switch on."""

    message = "Нет опубликованных версий — сначала опубликуйте схему."


def graph_issue_details(issues: list[GraphIssue]) -> list[dict[str, Any]]:
    """Issues of a graph in the contract ``FieldError`` format."""
    return [{"loc": list(issue.loc), "msg": issue.msg, "type": issue.type} for issue in issues]


class AutomationService:
    """Automations of users. A user sees only their own; an admin sees all (CLAUDE.md §7)."""

    def __init__(
        self,
        automations: AutomationRepository,
        executions: ExecutionRepository,
        credentials: CredentialRepository,
        credential_types: CredentialTypeRegistry,
        validator: GraphValidator,
        control: ControlPublisher,
        runs: RunPublisher,
        audit: AuditRepository,
        access: AccessService,
        groups: GroupRepository,
        users: UserRepository,
        notifier: LoginBotNotifier,
        signals: CollabSignals,
    ) -> None:
        """Init service.

        Args:
            automations: Automations repository.
            executions: Runs repository (last runs, queued test runs).
            credentials: Credentials repository (credentials of the schema nodes).
            credential_types: Known types of credentials (their names in errors).
            validator: Checks of schema graphs.
            control: Events about automations for the executor.
            runs: Tasks to run for the executor.
            audit: Journal of actions.
            access: Roles of the user on automations and groups.
            groups: Groups (the owner is told about publications).
            users: Users (whom to tell).
            notifier: Login bot.
            signals: Editors open on a deleted automation are disconnected.
        """
        self._automations = automations
        self._executions = executions
        self._credentials = credentials
        self._credential_types = credential_types
        self._validator = validator
        self._control = control
        self._runs = runs
        self._audit = audit
        self._access = access
        self._groups = groups
        self._users = users
        self._notifier = notifier
        self._signals = signals

    # ── CRUD ──

    async def list_page(
        self,
        user: User,
        group_id: UUID | None,
        status: AutomationStatus | None,
        search: str | None,
        limit: int,
        offset: int,
        owner_kind: str | None = None,
    ) -> tuple[list[AutomationWithLast], int]:
        """Automations of the space (personal or a group), recently changed first, with runs.

        Raises:
            EmptyResult: The user is not in the group (404).
        """
        if group_id is not None:
            await self._access.group(user, group_id, Need.READ)
        rows, total = await self._automations.list_page(
            self._access.scope(user), group_id, status, search, limit, offset, owner_kind
        )
        rows = await self._access.with_roles(user, rows)
        last = await self._executions.last_for_automations([row.id for row in rows])
        return [(row, last.get(row.id)) for row in rows], total

    async def create(
        self, user: User, name: str, description: str, group_id: UUID | None = None
    ) -> AutomationWithLast:
        """Create an automation with an empty draft: personal, or in a group (owner or editor).

        Raises:
            EmptyResult: The user is not in the group (404).
            ForbiddenError: A viewer of the group (403).
        """
        if group_id is not None:
            await self._access.group(user, group_id, Need.EDIT)
        row = await self._automations.create(
            CreateAutomationCommand(
                owner_id=user.id, name=name, description=description, group_id=group_id
            )
        )
        row = await self._access.with_role(user, row)
        logger.info(
            "Automation created.",
            extra={"context": {"automation_id": str(row.id), "user_id": str(user.id)}},
        )
        return row, None

    async def get(self, user: User, automation_id: UUID) -> AutomationWithLast:
        """Get an automation.

        Raises:
            EmptyResult: No such automation for the user (404).
        """
        return await self._with_last(await self._access.automation(user, automation_id, Need.READ))

    async def opened(self, user: User, automation_id: UUID) -> None:
        """Редактор открыт: запомнить для «Недавних».

        Raises:
            EmptyResult: Not visible to the user (404).
        """
        await self._access.automation(user, automation_id, Need.READ)
        await self._automations.remember_opened(user.id, automation_id)

    async def recent(self, user: User, group_id: UUID | None) -> list[Automation]:
        """«Недавние» пространства (до 5)."""
        return await self._automations.list_recent(user.id, group_id)

    async def update(
        self, user: User, automation_id: UUID, name: str | None, description: str | None
    ) -> AutomationWithLast:
        """Change the name and/or the description (owner or editor)."""
        checked = await self._access.automation(user, automation_id, Need.EDIT)
        row = await self._automations.update_info(
            automation_id, self._access.scope(user), name, description
        )
        await self._automations.mark_author(automation_id, user.id)
        await self._admin_trace(user, checked, "update")
        return await self._with_last(row, checked.my_role)

    async def delete(self, user: User, automation_id: UUID) -> None:
        """Delete a switched-off automation for good; its schema goes to the archive.

        Versions, runs, waits, values and AI spending of it are deleted without return.

        Raises:
            ActiveAutomationDeleteError: The automation is switched on (409).
            ForbiddenError: A group automation and the user is not the owner of the group (403).
        """
        checked = await self._access.automation(user, automation_id, Need.OWN)
        archive_id = await self._automations.delete_to_archive(
            automation_id, self._access.scope(user), user.id
        )
        await self._signals.automation_deleted(automation_id)
        await self._admin_trace(user, checked, "delete")
        await self._audit.add(
            AddAuditCommand(
                actor_id=user.id,
                action="automation.delete",
                object_type="automation",
                object_id=str(automation_id),
                group_id=checked.group_id,
                details={"archive_id": str(archive_id), "name": checked.name},
            )
        )
        logger.info(
            "Automation deleted, schema archived.",
            extra={"context": {"automation_id": str(automation_id), "user_id": str(user.id)}},
        )

    async def move_to_group(
        self, user: User, automation_id: UUID, group_id: UUID, mapping: dict[UUID, UUID | None]
    ) -> AutomationWithLast:
        """Move a switched-off personal automation into a group (with history and versions).

        Every personal credential of the schema is replaced by a credential of the group of the
        same type (``mapping``); not mapped ones are removed — the block shows «Не выбран бот».

        Raises:
            ConflictError: Already in a group, or switched on (409).
            ForbiddenError: Not the owner, or a viewer of the group (403).
            ValidationFailedError: A replacement is not of the group or of another type (422).
        """
        row = await self._access.automation(user, automation_id, Need.OWN)
        if row.group_id is not None:
            raise ConflictError("Автоматизация уже в группе.")
        await self._access.group(user, group_id, Need.EDIT)
        personal = {c.id: c.type for c in await self._credentials.list_for_owner(row.owner_id)}
        shared = {
            c.id: c.type for c in await self._credentials.list_for_owner(user.id, None, group_id)
        }
        full: dict[str, str | None] = {str(cid): None for cid in personal}
        for old, new in mapping.items():
            if new is not None and (new not in shared or shared[new] != personal.get(old)):
                raise ValidationFailedError(
                    [
                        {
                            "loc": ["body", "credentials", str(old)],
                            "msg": "Нужно подключение группы того же типа",
                            "type": "credential.wrong",
                        }
                    ],
                    "Замена подключения должна быть подключением группы того же типа.",
                )
            full[str(old)] = str(new) if new is not None else None
        await self._automations.move_to_group(automation_id, group_id, full)
        await self._automations.mark_author(automation_id, user.id)
        moved = await self._access.automation(user, automation_id, Need.READ)
        await self._log(user, moved, "automation.move", {"group_id": str(group_id)})
        return await self._with_last(moved)

    async def copy_to_personal(self, user: User, automation_id: UUID) -> AutomationWithLast:
        """A personal copy of the schema of a group automation, without credentials and history."""
        source = await self._access.automation(user, automation_id, Need.READ)
        created = await self._automations.create(
            CreateAutomationCommand(
                owner_id=user.id,
                name=f"{source.name} (копия)"[:200],
                description=source.description,
            )
        )
        await self._automations.copy_draft_without_credentials(source.id, created.id)
        row = await self._automations.get(created.id, user.id)
        return await self._with_last(row, "owner")

    # ── draft and versions ──

    async def save_draft(
        self, user: User, automation_id: UUID, graph: Graph, base_revision: int
    ) -> Automation:
        """Save the draft; only the structure is checked, an unfinished schema is fine.

        Raises:
            ValidationFailedError: Unknown blocks, broken edges (422).
            DraftConflictError: The draft was saved from another tab (409).
        """
        checked = await self._access.automation(user, automation_id, Need.EDIT)
        issues = self._validator.check_structure(graph)
        if issues:
            raise ValidationFailedError(graph_issue_details(issues), GRAPH_ERROR_MESSAGE)
        saved = await self._automations.save_draft(
            automation_id,
            self._access.scope(user),
            graph.model_dump(mode="json", by_alias=True),
            base_revision,
        )
        await self._automations.mark_author(automation_id, user.id)
        await self._admin_trace(user, checked, "draft")
        return saved

    async def publish(
        self, user: User, automation_id: UUID, request_id: str | None
    ) -> AutomationVersionDetail:
        """Check the draft fully and publish it as a new version.

        An active automation switches to the new version at once.

        Raises:
            ValidationFailedError: The schema has errors (422).
            DraftConflictError: The draft was saved from another tab during the check (409).
        """
        scope = self._access.scope(user)
        row = await self._access.automation(user, automation_id, Need.EDIT)
        hub = get_hub()
        if row.group_id is not None and hub is not None:
            # Совместная правка: публикуем состояние на момент нажатия — сначала запишем черновик.
            await hub.flush_now(automation_id)
            row = await self._access.automation(user, automation_id, Need.EDIT)
        await self._check_runnable(Graph.model_validate(row.draft_graph), row)
        version = await self._automations.publish(
            automation_id, scope, user.id, expected_revision=row.draft_revision
        )
        await self._automations.mark_author(automation_id, user.id)
        await self._log(user, row, "automation.publish", {"version": version.version})
        await self._admin_trace(user, row, "publish")
        await self._tell_owner_published(user, row, version.version)
        if row.group_id is not None and hub is not None:
            await hub.notify(
                automation_id, {"t": "published", "by": user.name, "version": version.version}
            )
        logger.info(
            "Draft published.",
            extra={
                "context": {"automation_id": str(automation_id), "version": version.version},
            },
        )
        if row.status == AutomationStatus.ACTIVE:
            await self._automations.set_status(
                automation_id, scope, AutomationStatus.ACTIVE, version.version
            )
            await self._notify(row, ControlEvent.ACTIVATED, version.version, request_id)
            version = await self._automations.get_version(automation_id, scope, version.version)
        return version

    async def get_version(
        self, user: User, automation_id: UUID, version: int
    ) -> AutomationVersionDetail:
        """Get a published version with its graph.

        Raises:
            EmptyResult: No such automation or version (404).
        """
        return await self._automations.get_version(automation_id, self._access.scope(user), version)

    # ── switching on and off ──

    async def activate(
        self, user: User, automation_id: UUID, request_id: str | None
    ) -> AutomationWithLast:
        """Switch on the latest published version.

        Raises:
            NoPublishedVersionError: Nothing is published yet (409).
            ValidationFailedError: A connection of the version is deleted or of another type (422).
        """
        scope = self._access.scope(user)
        row = await self._access.automation(user, automation_id, Need.EDIT)
        role = row.my_role
        if row.latest_version is None:
            raise NoPublishedVersionError
        # Подключение могли удалить после публикации: включать такую версию нельзя.
        version = await self._automations.get_version(automation_id, scope, row.latest_version)
        await self._check_runnable(Graph.model_validate(version.graph), row)
        row = await self._automations.set_status(
            automation_id, scope, AutomationStatus.ACTIVE, row.latest_version
        )
        await self._automations.mark_author(automation_id, user.id, activated=True)
        await self._log(user, row, "automation.activate", {"version": row.latest_version})
        await self._admin_trace(user, row, "activate")
        await self._notify(row, ControlEvent.ACTIVATED, row.latest_version, request_id)
        return await self._with_last(row, role)

    async def deactivate(
        self, user: User, automation_id: UUID, request_id: str | None
    ) -> AutomationWithLast:
        """Switch the automation off. Switching off a switched-off one changes nothing."""
        checked = await self._access.automation(user, automation_id, Need.EDIT)
        row = await self._automations.set_status(
            automation_id, self._access.scope(user), AutomationStatus.INACTIVE, None
        )
        await self._notify(row, ControlEvent.DEACTIVATED, None, request_id)
        await self._log(user, row, "automation.deactivate")
        await self._admin_trace(user, checked, "deactivate")
        return await self._with_last(row, checked.my_role)

    # ── test run ──

    async def test_run(
        self,
        user: User,
        automation_id: UUID,
        version: int | None,
        trigger_payload: dict[str, Any],
        request_id: str | None,
        trigger_node_id: str | None = None,
    ) -> UUID:
        """Queue a test run of the draft (``version=None``) or of a published version.

        With several triggers ``trigger_node_id`` picks the one to start from (default — the
        first).

        The API inserts the ``queued`` row itself so the site can poll the run at once,
        and the executor writes everything after ``queued`` (CLAUDE.md §3, §13).

        Returns:
            Id of the queued run.

        Raises:
            ValidationFailedError: The schema has errors or the payload does not fit the
                trigger (422).
            EmptyResult: No such automation or version (404).
        """
        scope = self._access.scope(user)
        row = await self._access.automation(user, automation_id, Need.EDIT)
        if version is None:
            graph_json = row.draft_graph
        else:
            graph_json = (await self._automations.get_version(automation_id, scope, version)).graph
        graph = Graph.model_validate(graph_json)
        await self._check_runnable(graph, row)
        node, payload = self._check_trigger_payload(graph, trigger_payload, trigger_node_id)

        execution = await self._executions.create(
            CreateExecutionCommand(
                automation_id=automation_id,
                version=version,
                draft_graph=graph_json if version is None else None,
                is_test=True,
                trigger_payload=payload,
                started_by=user.id,
                trigger_node_id=node,
            )
        )
        context = {"automation_id": str(automation_id), "execution_id": str(execution.id)}
        logger.info("Test run queued.", extra={"context": context})
        try:
            await self._runs.publish(RunMessage(execution_id=execution.id, request_id=request_id))
        except Exception as error:  # boundary: the queued row stays, the reconcile republishes it
            logger.warning(
                "Run task is not published, it stays queued.",
                extra={"context": {**context, "error": repr(error)}},
            )
        return execution.id

    # ── helpers ──

    async def _log(
        self, user: User, row: Automation, action: str, details: dict[str, Any] | None = None
    ) -> None:
        """Journal: publications and switching of group automations (and personal ones)."""
        await self._audit.add(
            AddAuditCommand(
                actor_id=user.id,
                action=action,
                object_type="automation",
                object_id=str(row.id),
                group_id=row.group_id,
                details={"name": row.name, **(details or {})},
            )
        )

    async def _admin_trace(self, user: User, row: Automation, action: str) -> None:
        """Админ в режиме админа изменил чужое: журнал с пометкой «админ» и сообщение владельцу.

        ТЗ «удобство», п. 2. Правки черновика пишутся в журнал и сообщаются владельцу не чаще раза
        в час; публикация, включение, выключение и удаление — в журнал всегда.
        """
        if not sees_all(user) or (row.group_id is None and row.owner_id == user.id):
            return
        if row.group_id is not None and await self._groups.role_of(row.group_id, user.id):
            return  # участник группы правит как обычно
        recent = await self._audit.recent_exists(user.id, str(row.id), "admin.", 60)
        if action != "draft" or not recent:
            await self._log(user, row, f"admin.{action}")
        if recent:
            return
        owner_id = (
            (await self._groups.get(row.group_id, None)).owner_id if row.group_id else row.owner_id
        )
        owner = await self._users.get(owner_id)
        what = _ADMIN_ACTIONS.get(action, "изменил(а)")
        await self._notifier.send(
            owner.telegram_id, f"🛡 Администратор {user.name} {what} автоматизацию «{row.name}»."
        )

    async def _tell_owner_published(self, user: User, row: Automation, version: int) -> None:
        """Tell the owner of the group about a publication by somebody else (setting of the group).

        It protects the owner: his credentials work in the published schema.
        """
        if row.group_id is None:
            return
        group = await self._groups.get(row.group_id, None)
        if not group.notify_publish or group.owner_id == user.id:
            return
        owner = await self._users.get(group.owner_id)
        await self._notifier.send(
            owner.telegram_id,
            f"📦 {user.name} опубликовал(а) версию {version} автоматизации «{row.name}» "
            f"в группе «{group.name}».",
        )

    async def _with_last(self, row: Automation, role: str | None = None) -> AutomationWithLast:
        """Automation with its last run (and the role of the user, if the row lost it)."""
        if role is not None:
            row = row.model_copy(update={"my_role": role})
        last = await self._executions.last_for_automations([row.id])
        return row, last.get(row.id)

    async def _check_runnable(self, graph: Graph, row: Automation) -> None:
        """Full check of a graph before publishing or a test run.

        Args:
            graph: Graph to check.
            row: Its automation.

        Raises:
            ValidationFailedError: The graph has errors (422).
        """
        issues = self._validator.validate_graph(graph)
        if not issues:
            refs = self._validator.credential_refs(graph)
            issues = await self._credential_issues(refs, row)
        if issues:
            raise ValidationFailedError(graph_issue_details(issues), GRAPH_ERROR_MESSAGE)

    async def _credential_issues(
        self, refs: list[CredentialRef], automation: Automation
    ) -> list[GraphIssue]:
        """Credentials of the nodes are of the automation and have the type the block needs.

        A personal automation — personal credentials of its owner (not of the admin who
        publishes it); a group automation — only credentials of its group.

        Args:
            refs: Credentials used by the nodes of a graph.
            automation: The automation.
        """
        if not refs:
            return []
        rows = await self._credentials.list_for_owner(
            automation.owner_id, None, automation.group_id
        )
        owned = {row.id: row.type for row in rows}
        issues: list[GraphIssue] = []
        for ref in refs:
            loc: tuple[str | int, ...] = ("nodes", ref.node_id, "settings", ref.field)
            found = owned.get(ref.credential_id)
            if found is None:
                issues.append(GraphIssue(loc, "Подключение не найдено", "credential.not_found"))
            elif not fits(ref.credential_type, found):
                title = self._credential_types.title_of(str(ref.credential_type))
                issues.append(
                    GraphIssue(loc, f"Нужно подключение типа «{title}»", "credential.wrong_type")
                )
        return issues

    def _check_trigger_payload(
        self, graph: Graph, payload: dict[str, Any], node_id: str | None = None
    ) -> tuple[str, dict[str, Any]]:
        """Check test data against the output of the trigger (``node_id`` or the first one).

        Returns:
            The trigger node and the payload as the trigger outputs it (types converted,
            defaults filled).

        Raises:
            ValidationFailedError: No such trigger, or the payload does not fit it (422).
        """
        found = self._validator.find_trigger(graph, node_id)
        if found is None:
            detail = {
                "loc": ["body", "trigger_node_id"],
                "msg": "Нет такого триггера",
                "type": "value_error",
            }
            raise ValidationFailedError([detail] if node_id else [], GRAPH_ERROR_MESSAGE)
        trigger, block = found
        try:
            output = block.Output.model_validate(payload)
        except ValidationError as error:
            details = [
                {
                    "loc": ["body", "trigger_payload", *item["loc"]],
                    "msg": validation_message(item),
                    "type": item["type"],
                }
                for item in error.errors()
            ]
            raise ValidationFailedError(details, "Тестовые данные не подходят триггеру.") from error
        result: dict[str, Any] = output.model_dump(mode="json", by_alias=True)
        return trigger.id, result

    async def _notify(
        self,
        row: Automation,
        event: ControlEvent,
        version: int | None,
        request_id: str | None,
    ) -> None:
        """Tell the executor about the change; the database already has it.

        A failed publish does not fail the request: the reconcile of the executor reads
        the switched-on automations from the database (stage 8).
        """
        message = ControlMessage(
            event=event,
            automation_id=row.id,
            owner_id=row.owner_id,
            version=version,
            request_id=request_id,
        )
        try:
            await self._control.publish(message)
        except Exception as error:  # boundary: see the docstring
            logger.warning(
                "Control message is not published.",
                extra={
                    "context": {
                        "automation_id": str(row.id),
                        "event": event,
                        "error": repr(error),
                    },
                },
            )
