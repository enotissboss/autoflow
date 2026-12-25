"""Repository of the ``credentials`` table."""

from uuid import UUID

from allautimize.application.models.db.credentials import (
    CreateCredentialCommand,
    Credential,
    CredentialSecret,
    CredentialUsage,
)
from allautimize.application.repositories.postgresql.automations import remap_credentials
from allautimize.application.repositories.postgresql.base_repository import BaseRepository
from allautimize.application.repositories.postgresql.handlers.handle_exception import (
    handle_exception,
)
from allautimize.core.models.exceptions.repository import EmptyResult

__all__ = ["CredentialRepository"]

#: str: A setting of a node holds the credential: ``credential_id`` and the other credential
#: fields too (``tronscan_credential_id``, ``jira_credential_id``…). An id is a UUID: no other
#: setting equals it by chance.
_NODE_USES = "'$.nodes[*].settings.* ? (@ == $id)'"

#: str: Not deleted automations whose draft or running version refers to the credential
#: ``c`` in any setting of any node (FROM and WHERE, without SELECT).
_USING_AUTOMATIONS = f"""
     FROM automations a
     LEFT JOIN automation_versions v
            ON v.automation_id = a.id AND v.version = a.active_version
     WHERE a.deleted_at IS NULL
       AND a.group_id IS NOT DISTINCT FROM c.group_id
       AND (c.group_id IS NOT NULL OR a.owner_id = c.owner_id)
       AND (jsonb_path_exists(a.draft_graph, {_NODE_USES}, jsonb_build_object('id', c.id::text))
            OR coalesce(jsonb_path_exists(v.graph, {_NODE_USES},
                                          jsonb_build_object('id', c.id::text)), false))
"""

#: str: Number of such automations.
_USED_IN_AUTOMATIONS = f"(SELECT count(*) {_USING_AUTOMATIONS})"

_CREDENTIAL_COLUMNS = f"""
    c.id, c.owner_id, c.group_id, c.type, c.name, c.created_at, c.updated_at,
    {_USED_IN_AUTOMATIONS} AS used_in_automations
"""

#: str: The credential exists, is not deleted and belongs to the owner ``$2``.
_VISIBLE = "c.id = $1 AND c.owner_id = $2 AND c.deleted_at IS NULL"


class CredentialRepository(BaseRepository):
    """Credentials of users. A credential is visible only to its owner.

    Secrets are stored encrypted (``infrastructure/crypto.py``) and are read only by
    :meth:`get_secret`; other methods never return them.
    """

    @handle_exception
    async def create(self, cmd: CreateCredentialCommand) -> Credential:
        """Create a credential.

        Raises:
            ForeignKeyViolation: No such owner.
            UniqueViolation: A credential with the same ``secret_hash`` exists (the same bot).
        """
        query = f"""
            WITH c AS (
                INSERT INTO credentials
                    (owner_id, type, name, data_encrypted, secret_hash, group_id)
                VALUES ($1, $2, $3, $4, $5, $6)
                RETURNING *
            )
            SELECT {_CREDENTIAL_COLUMNS} FROM c
        """
        async with self.session_factory() as conn:
            row = await conn.fetchrow(
                query,
                cmd.owner_id,
                cmd.type,
                cmd.name,
                cmd.data_encrypted,
                cmd.secret_hash,
                cmd.group_id,
            )
        return Credential.model_validate(dict(row))

    @handle_exception
    async def list_without_hash(self, type_: str) -> list[CredentialSecret]:
        """Live credentials of the type without ``secret_hash`` (created before migration 0007)."""
        query = """
            SELECT c.id, c.owner_id, c.type, c.data_encrypted
            FROM credentials c
            WHERE c.type = $1 AND c.secret_hash IS NULL AND c.deleted_at IS NULL
            ORDER BY c.created_at, c.id
        """
        async with self.session_factory() as conn:
            rows = await conn.fetch(query, type_)
        return [CredentialSecret.model_validate(dict(row)) for row in rows]

    @handle_exception
    async def set_secret_hash(self, credential_id: UUID, secret_hash: str) -> None:
        """Fill ``secret_hash`` of an old credential.

        Raises:
            UniqueViolation: Another live credential has the same hash (the same bot).
        """
        async with self.session_factory() as conn:
            await conn.execute(
                "UPDATE credentials SET secret_hash = $2 WHERE id = $1", credential_id, secret_hash
            )

    @handle_exception
    async def transfer(self, credential_id: UUID, owner_id: UUID, group_id: UUID | None) -> None:
        """Подарить подключение: новый владелец (и группа). Секрет не трогается.

        Raises:
            EmptyResult: Подключения нет (удалено).
        """
        query = """
            UPDATE credentials SET owner_id = $2, group_id = $3, updated_at = now()
            WHERE id = $1 AND deleted_at IS NULL
        """
        async with self.session_factory() as conn:
            result = await conn.execute(query, credential_id, owner_id, group_id)
        if result == "UPDATE 0":
            raise EmptyResult

    @handle_exception
    async def get_any(self, credential_id: UUID) -> Credential:
        """A not deleted credential of anybody; who may see it decides the service.

        Raises:
            EmptyResult: No such credential, or it is deleted.
        """
        query = f"""SELECT {_CREDENTIAL_COLUMNS} FROM credentials c
                    WHERE c.id = $1 AND c.deleted_at IS NULL"""
        async with self.session_factory() as conn:
            row = await conn.fetchrow(query, credential_id)
        if row is None:
            raise EmptyResult
        return Credential.model_validate(dict(row))

    @handle_exception
    async def get(self, credential_id: UUID, owner_id: UUID) -> Credential:
        """Get a credential without its secret.

        Raises:
            EmptyResult: No such credential, it is deleted or belongs to another user.
        """
        query = f"SELECT {_CREDENTIAL_COLUMNS} FROM credentials c WHERE {_VISIBLE}"
        async with self.session_factory() as conn:
            row = await conn.fetchrow(query, credential_id, owner_id)
        if row is None:
            raise EmptyResult
        return Credential.model_validate(dict(row))

    @handle_exception
    async def list_usages(self, credential_id: UUID, owner_id: UUID) -> list[CredentialUsage]:
        """Automations that use the credential, the same ones ``used_in_automations`` counts.

        Raises:
            EmptyResult: No such credential, it is deleted or belongs to another user.
        """
        query = f"""
            SELECT a.id AS automation_id, a.name, a.status
            FROM credentials c, LATERAL (SELECT a.* {_USING_AUTOMATIONS}) a
            WHERE {_VISIBLE}
            ORDER BY a.created_at DESC, a.id
        """
        async with self.session_factory() as conn:
            rows = await conn.fetch(query, credential_id, owner_id)
            if not rows:
                exists = await conn.fetchval(
                    f"SELECT true FROM credentials c WHERE {_VISIBLE}", credential_id, owner_id
                )
                if not exists:
                    raise EmptyResult
        return [CredentialUsage.model_validate(dict(row)) for row in rows]

    @handle_exception
    async def list_for_owner(
        self,
        owner_id: UUID,
        type_: str | list[str] | None = None,
        group_id: UUID | None = None,
    ) -> list[Credential]:
        """Personal credentials of the owner, or credentials of a group; newest first.

        Args:
            owner_id: Owner (for personal ones).
            type_: Only credentials of this type or of these types (``None`` — all).
            group_id: Credentials of this group instead of the personal ones.
        """
        types = [type_] if isinstance(type_, str) else type_
        query = f"""
            SELECT {_CREDENTIAL_COLUMNS}
            FROM credentials c
            WHERE c.deleted_at IS NULL AND ($2::text[] IS NULL OR c.type = ANY($2::text[]))
              AND (CASE WHEN $3::uuid IS NULL THEN c.owner_id = $1 AND c.group_id IS NULL
                        ELSE c.group_id = $3 END)
            ORDER BY c.created_at DESC, c.id
        """
        async with self.session_factory() as conn:
            rows = await conn.fetch(query, owner_id, types, group_id)
        return [Credential.model_validate(dict(row)) for row in rows]

    @handle_exception
    async def get_secret(self, credential_id: UUID, owner_id: UUID) -> CredentialSecret:
        """Get the encrypted secret. Only for the execution context.

        Raises:
            EmptyResult: No such credential, it is deleted or belongs to another user.
        """
        query = f"""
            SELECT c.id, c.owner_id, c.type, c.data_encrypted
            FROM credentials c
            WHERE {_VISIBLE}
        """
        async with self.session_factory() as conn:
            row = await conn.fetchrow(query, credential_id, owner_id)
        if row is None:
            raise EmptyResult
        return CredentialSecret.model_validate(dict(row))

    @handle_exception
    async def update_info(
        self,
        credential_id: UUID,
        owner_id: UUID,
        name: str | None,
        data_encrypted: bytes | None,
    ) -> Credential:
        """Rename and/or replace the secret. ``None`` keeps the field.

        Raises:
            EmptyResult: No such credential.
        """
        query = f"""
            WITH c AS (
                UPDATE credentials AS c
                SET name = coalesce($3, c.name),
                    data_encrypted = coalesce($4, c.data_encrypted),
                    updated_at = now()
                WHERE {_VISIBLE}
                RETURNING *
            )
            SELECT {_CREDENTIAL_COLUMNS} FROM c
        """
        async with self.session_factory() as conn:
            row = await conn.fetchrow(query, credential_id, owner_id, name, data_encrypted)
        if row is None:
            raise EmptyResult
        return Credential.model_validate(dict(row))

    @handle_exception
    async def soft_delete(self, credential_id: UUID, owner_id: UUID) -> list[tuple[UUID, UUID]]:
        """Delete and detach a credential atomically; return switched-off automations.

        Published versions stay immutable. Bump draft revisions even when only a
        published version uses the key: editors must reload and publish a fixed draft.

        Raises:
            EmptyResult: No such credential.
        """
        deactivated: list[tuple[UUID, UUID]] = []
        async with self.session_factory() as conn, conn.transaction():
            credential = await conn.fetchrow(
                f"SELECT c.group_id FROM credentials c WHERE {_VISIBLE} FOR UPDATE",
                credential_id,
                owner_id,
            )
            if credential is None:
                raise EmptyResult
            rows = await conn.fetch(
                f"""SELECT a.id, a.owner_id, a.status, a.draft_graph
                    FROM automations a
                    WHERE a.group_id IS NOT DISTINCT FROM $3::uuid
                      AND ($3::uuid IS NOT NULL OR a.owner_id = $2)
                      AND (jsonb_path_exists(a.draft_graph, {_NODE_USES},
                                            jsonb_build_object('id', $1::text))
                           OR EXISTS (
                               SELECT 1 FROM automation_versions v
                               WHERE v.automation_id = a.id
                                 AND v.version IN (a.active_version, a.latest_version)
                                 AND jsonb_path_exists(v.graph, {_NODE_USES},
                                                       jsonb_build_object('id', $1::text))))
                    ORDER BY a.id FOR UPDATE OF a""",
                str(credential_id),
                owner_id,
                credential["group_id"],
            )
            for row in rows:
                await conn.execute(
                    """UPDATE automations SET draft_graph = $2,
                           draft_revision = draft_revision + 1, draft_updated_at = now(),
                           status = 'inactive', active_version = NULL, updated_at = now()
                       WHERE id = $1""",
                    row["id"],
                    remap_credentials(row["draft_graph"], {str(credential_id): None}),
                )
                if row["status"] == "active":
                    deactivated.append((row["id"], row["owner_id"]))
            await conn.execute(
                f"UPDATE credentials AS c SET deleted_at = now() WHERE {_VISIBLE}",
                credential_id,
                owner_id,
            )
        return deactivated
