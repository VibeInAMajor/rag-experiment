"""Immutable content metadata bound to the existing source-version transaction."""

from __future__ import annotations

import json
import re
from collections import Counter
from datetime import UTC
from typing import TYPE_CHECKING, Any

from psycopg import AsyncConnection
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from apps.workbench.content.content_models import (
    ContentError,
    ContentRepresentation,
    ContentScope,
    DocumentAsset,
    DocumentElement,
    EvidenceReference,
    PreparedContent,
    ResolvedEvidence,
)
from apps.workbench.persistence.models import (
    Chunk,
    SourceVersion,
    SourceVersionPage,
    SourceVersionRecord,
    VersionOriginal,
    WorkspaceContext,
)

if TYPE_CHECKING:
    from apps.workbench.postgres.postgres import PostgresPersistence

_TABLES = (
    "document_assets",
    "document_elements",
    "content_representations",
    "evidence_references",
    "chunk_evidence_links",
)
_RESOLVED_COLUMNS = "e.record AS evidence,d.record AS element,r.record AS representation,a.record AS asset"
_RESOLVED_FROM = (
    "FROM workbench.evidence_references e JOIN workbench.source_versions v "
    "ON (v.workspace_id,v.source_id,v.version_id)=(e.workspace_id,e.source_id,e.version_id) "
    "AND v.status IN ('active','superseded') JOIN workbench.document_elements d "
    "ON (d.workspace_id,d.source_id,d.version_id,d.element_id)="
    "(e.workspace_id,e.source_id,e.version_id,e.element_id) "
    "LEFT JOIN workbench.content_representations r ON (r.workspace_id,r.source_id,r.version_id,r.representation_id)="
    "(e.workspace_id,e.source_id,e.version_id,e.representation_id) "
    "LEFT JOIN workbench.document_assets a ON (a.workspace_id,a.source_id,a.version_id,a.asset_id)="
    "(e.workspace_id,e.source_id,e.version_id,COALESCE(e.asset_id,r.asset_id)) "
)
_ORIGINAL_JOIN = (
    "LEFT JOIN LATERAL(SELECT a.record FROM workbench.document_assets a WHERE "
    "(a.workspace_id,a.source_id,a.version_id)=(v.workspace_id,v.source_id,v.version_id) "
    "AND a.derivation_parent_asset_id IS NULL AND a.content_sha256=v.content_hash "
    "AND a.record->>'retention_class'='original' AND a.record->>'storage_state'<>'orphaned' "
    'ORDER BY a.created_at,a.asset_id COLLATE "C" LIMIT 1) original ON true '
)
_ABSENT_ORIGINAL_JOIN = "LEFT JOIN LATERAL(SELECT NULL::jsonb AS record) original ON true "
_SHA256 = re.compile(r"[a-f0-9]{64}")


def _version_record(row: dict[str, Any]) -> SourceVersionRecord:
    asset = None
    if row["original_asset"] is not None:
        try:
            asset = DocumentAsset.model_validate_json(json.dumps(row["original_asset"]))
        except ValidationError:
            # History remains inspectable when an original's metadata cannot qualify.
            asset = None
    digest = row["content_hash"]
    return SourceVersionRecord(
        version_id=row["version_id"],
        status=row["status"],
        created_at=row["created_at"].astimezone(UTC).isoformat(),
        content_sha256=digest if _SHA256.fullmatch(digest) is not None else None,
        original_byte_length=asset.byte_length if asset is not None else None,
        original_asset=asset,
    )


async def list_source_versions(
    repository: PostgresPersistence,
    context: WorkspaceContext,
    *,
    source_id: str,
    limit: int = 25,
    after_version_id: str | None = None,
) -> SourceVersionPage:
    """Read published history without requiring a byte store or inventing historical originals."""
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ContentError("CONTENT_CONTRACT_VIOLATION")
    async with repository._transaction(context, operation="list_source_versions", repeatable_read=True) as connection:
        revision = await repository._verify_schema(connection)
        source = await (
            await connection.execute(
                "SELECT 1 FROM workbench.sources WHERE workspace_id=%s AND source_id=%s",
                (context.workspace_id, source_id),
            )
        ).fetchone()
        if source is None:
            raise ContentError("EVIDENCE_NOT_AVAILABLE")
        anchor = None
        if after_version_id is not None:
            anchor = await (
                await connection.execute(
                    "SELECT created_at,version_id FROM workbench.source_versions WHERE workspace_id=%s "
                    "AND source_id=%s AND version_id=%s AND status IN ('active','superseded')",
                    (context.workspace_id, source_id, after_version_id),
                )
            ).fetchone()
            if anchor is None:
                raise ContentError("EVIDENCE_VERSION_MISMATCH")
        original_join = _ORIGINAL_JOIN if revision >= "0006" else _ABSENT_ORIGINAL_JOIN
        query = (
            "SELECT v.version_id,v.status,v.created_at,v.content_hash,original.record AS original_asset "
            f"FROM workbench.source_versions v {original_join} WHERE v.workspace_id=%s AND v.source_id=%s "
            "AND v.status IN ('active','superseded') "
        )
        parameters: list[Any] = [context.workspace_id, source_id]
        if anchor is not None:
            query += 'AND (v.created_at,v.version_id COLLATE "C")<(%s,%s COLLATE "C") '
            parameters.extend((anchor["created_at"], anchor["version_id"]))
        query += 'ORDER BY v.created_at DESC,v.version_id COLLATE "C" DESC LIMIT %s'
        parameters.append(limit + 1)
        rows = await (await connection.execute(query, parameters)).fetchall()
        items = [_version_record(row) for row in rows[:limit]]
        return SourceVersionPage(
            workspace_id=context.workspace_id,
            source_id=source_id,
            items=items,
            next_after_version_id=items[-1].version_id if len(rows) > limit else None,
        )


async def get_version_original(
    repository: PostgresPersistence, context: WorkspaceContext, *, source_id: str, version_id: str
) -> VersionOriginal:
    """Select a root original by the immutable version hash, never a caption, crop or active pointer."""
    async with repository._transaction(context, operation="get_version_original", repeatable_read=True) as connection:
        revision = await repository._verify_schema(connection)
        if revision < "0006":
            raise ContentError("EVIDENCE_NOT_AVAILABLE")
        row = await (
            await connection.execute(
                "SELECT v.content_hash,original.record AS original_asset,"
                "(SELECT c.title FROM workbench.chunks c WHERE "
                "(c.workspace_id,c.source_id,c.version_id)=(v.workspace_id,v.source_id,v.version_id) "
                'ORDER BY c.chunk_id COLLATE "C" LIMIT 1) AS original_filename '
                f"FROM workbench.source_versions v {_ORIGINAL_JOIN} "
                "WHERE v.workspace_id=%s AND v.source_id=%s AND v.version_id=%s "
                "AND v.status IN ('active','superseded')",
                (context.workspace_id, source_id, version_id),
            )
        ).fetchone()
        if row is None or row["original_asset"] is None:
            raise ContentError("EVIDENCE_NOT_AVAILABLE")
        try:
            return VersionOriginal(
                workspace_id=context.workspace_id,
                source_id=source_id,
                version_id=version_id,
                content_sha256=row["content_hash"],
                filename=row["original_filename"],
                asset=DocumentAsset.model_validate_json(json.dumps(row["original_asset"])),
            )
        except ValidationError:
            raise ContentError("EVIDENCE_INCOMPLETE") from None


async def content_ready(repository: PostgresPersistence, context: WorkspaceContext) -> bool:
    """Verify the additive schema, forced isolation and immutable record guards."""
    async with repository._transaction(context, operation="content_ready") as connection:
        revision = await repository._verify_schema(connection)
        await repository._require_workspace(connection, context)
        if revision < "0006":
            return False
        rows = await (
            await connection.execute(
                "SELECT c.relname,c.relrowsecurity,c.relforcerowsecurity,"
                "pg_get_userbyid(c.relowner)<>current_user AS separate_owner,"
                "EXISTS(SELECT 1 FROM pg_trigger t WHERE t.tgrelid=c.oid AND t.tgname='immutable_content_record' "
                "AND t.tgenabled IN ('O','A')) AS immutable "
                "FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                "WHERE n.nspname='workbench' AND c.relname=ANY(%s)",
                (list(_TABLES),),
            )
        ).fetchall()
        source_guard = await (
            await connection.execute(
                "SELECT 1 FROM pg_trigger WHERE tgrelid='workbench.source_versions'::regclass "
                "AND tgname='immutable_evidence_source_version' AND tgenabled IN ('O','A')"
            )
        ).fetchone()
        return (
            source_guard is not None
            and len(rows) == len(_TABLES)
            and all(
                row["relrowsecurity"] and row["relforcerowsecurity"] and row["separate_owner"] and row["immutable"]
                for row in rows
            )
        )


def _validate_publication(
    context: WorkspaceContext, *, version: SourceVersion, chunks: list[Chunk], content: PreparedContent
) -> PreparedContent:
    try:
        prepared = PreparedContent.model_validate_json(content.model_dump_json())
    except ValidationError:
        raise ContentError("CONTENT_CONTRACT_VIOLATION") from None
    if (prepared.workspace_id, prepared.source_id, prepared.version_id) != (
        context.workspace_id,
        version.source_id,
        version.version_id,
    ):
        raise ContentError("CONTENT_CONTRACT_VIOLATION")
    chunk_ids = {chunk.chunk_id for chunk in chunks}
    if any(link.chunk_id not in chunk_ids for link in prepared.chunk_links):
        raise ContentError("CONTENT_CONTRACT_VIOLATION")
    if any(count > 256 for count in Counter(link.chunk_id for link in prepared.chunk_links).values()):
        raise ContentError("CONTENT_CONTRACT_VIOLATION")
    assets = {asset.asset_id: asset for asset in prepared.assets}
    for representation in prepared.representations:
        if representation.representation_kind == "original_source" and representation.asset_id is not None:
            asset = assets[representation.asset_id]
            if asset.derivation_parent_asset_id is None and asset.content_sha256 != version.content_hash:
                raise ContentError("CONTENT_CONTRACT_VIOLATION")
    return prepared


async def publish_content(
    connection: AsyncConnection[dict[str, Any]],
    context: WorkspaceContext,
    *,
    version: SourceVersion,
    chunks: list[Chunk],
    content: PreparedContent,
) -> None:
    """Insert only inside the existing publisher, before changing the active source version."""
    prepared = _validate_publication(context, version=version, chunks=chunks, content=content)
    for asset in prepared.assets:
        await connection.execute(
            "INSERT INTO workbench.document_assets(workspace_id,source_id,version_id,asset_id,storage_ref,"
            "content_sha256,byte_length,derivation_parent_asset_id,record) VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                asset.workspace_id,
                asset.source_id,
                asset.version_id,
                asset.asset_id,
                asset.storage_ref,
                asset.content_sha256,
                asset.byte_length,
                asset.derivation_parent_asset_id,
                Jsonb(asset.model_dump(mode="json")),
            ),
        )
    for element in prepared.elements:
        await connection.execute(
            "INSERT INTO workbench.document_elements(workspace_id,source_id,version_id,element_id,"
            "parent_element_id,record) "
            "VALUES(%s,%s,%s,%s,%s,%s)",
            (
                element.workspace_id,
                element.source_id,
                element.version_id,
                element.element_id,
                element.parent_element_id,
                Jsonb(element.model_dump(mode="json")),
            ),
        )
    for representation in prepared.representations:
        await connection.execute(
            "INSERT INTO workbench.content_representations(workspace_id,source_id,version_id,representation_id,"
            "element_id,asset_id,record) VALUES(%s,%s,%s,%s,%s,%s,%s)",
            (
                representation.workspace_id,
                representation.source_id,
                representation.version_id,
                representation.representation_id,
                representation.element_id,
                representation.asset_id,
                Jsonb(representation.model_dump(mode="json")),
            ),
        )
    for evidence in prepared.evidence_references:
        await connection.execute(
            "INSERT INTO workbench.evidence_references(workspace_id,source_id,version_id,evidence_id,element_id,"
            "representation_id,asset_id,record) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                evidence.workspace_id,
                evidence.source_id,
                evidence.version_id,
                evidence.evidence_id,
                evidence.element_id,
                evidence.representation_id,
                evidence.asset_id,
                Jsonb(evidence.model_dump(mode="json")),
            ),
        )
    for link in prepared.chunk_links:
        await connection.execute(
            "INSERT INTO workbench.chunk_evidence_links(workspace_id,source_id,version_id,chunk_id,element_id,"
            "representation_id,evidence_id,record) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                link.workspace_id,
                link.source_id,
                link.version_id,
                link.chunk_id,
                link.element_id,
                link.representation_id,
                link.evidence_id,
                Jsonb(link.model_dump(mode="json")),
            ),
        )


def _resolved(row: dict[str, Any]) -> ResolvedEvidence:
    try:
        return ResolvedEvidence(
            evidence=EvidenceReference.model_validate_json(json.dumps(row["evidence"])),
            element=DocumentElement.model_validate_json(json.dumps(row["element"])),
            representation=None
            if row["representation"] is None
            else ContentRepresentation.model_validate_json(json.dumps(row["representation"])),
            asset=None if row["asset"] is None else DocumentAsset.model_validate_json(json.dumps(row["asset"])),
        )
    except ValidationError:
        raise ContentError("EVIDENCE_INCOMPLETE") from None


async def get_evidence(
    repository: PostgresPersistence, context: WorkspaceContext, *, source_id: str, version_id: str, evidence_id: str
) -> ResolvedEvidence:
    """Read an exact version; a superseded version never redirects to its replacement."""
    async with repository._transaction(context, operation="get_evidence", repeatable_read=True) as connection:
        row = await (
            await connection.execute(
                f"SELECT {_RESOLVED_COLUMNS} {_RESOLVED_FROM} WHERE "
                "e.workspace_id=%s AND e.source_id=%s AND e.version_id=%s AND e.evidence_id=%s",
                (context.workspace_id, source_id, version_id, evidence_id),
            )
        ).fetchone()
        if row is not None:
            return _resolved(row)
        other_version = await (
            await connection.execute(
                "SELECT 1 FROM workbench.evidence_references WHERE workspace_id=%s "
                "AND source_id=%s AND evidence_id=%s LIMIT 1",
                (context.workspace_id, source_id, evidence_id),
            )
        ).fetchone()
        raise ContentError("EVIDENCE_VERSION_MISMATCH" if other_version is not None else "EVIDENCE_NOT_AVAILABLE")


async def list_chunk_evidence(
    repository: PostgresPersistence, context: WorkspaceContext, *, source_id: str, version_id: str, chunk_id: str
) -> list[ResolvedEvidence]:
    """Read bounded evidence links for an exact historical or active chunk."""
    async with repository._transaction(context, operation="list_chunk_evidence", repeatable_read=True) as connection:
        rows = await (
            await connection.execute(
                f"SELECT {_RESOLVED_COLUMNS} {_RESOLVED_FROM} JOIN workbench.chunk_evidence_links l "
                "ON (l.workspace_id,l.source_id,l.version_id,l.evidence_id)="
                "(e.workspace_id,e.source_id,e.version_id,e.evidence_id) WHERE "
                "l.workspace_id=%s AND l.source_id=%s AND l.version_id=%s AND l.chunk_id=%s "
                'ORDER BY e.evidence_id COLLATE "C" LIMIT 257',
                (context.workspace_id, source_id, version_id, chunk_id),
            )
        ).fetchall()
        if len(rows) > 256:
            raise ContentError("EVIDENCE_INCOMPLETE")
        return [_resolved(row) for row in rows]


async def asset_referenced(
    repository: PostgresPersistence, context: WorkspaceContext, *, scope: ContentScope, storage_ref: str
) -> bool:
    """Prove durable reference ownership before operator-managed orphan collection."""
    if context.workspace_id != scope.workspace_id:
        raise ContentError("EVIDENCE_NOT_AVAILABLE")
    async with repository._transaction(context, operation="asset_referenced") as connection:
        row = await (
            await connection.execute(
                "SELECT 1 FROM workbench.document_assets WHERE workspace_id=%s AND source_id=%s "
                "AND version_id=%s AND storage_ref=%s",
                (context.workspace_id, scope.source_id, scope.version_id, storage_ref),
            )
        ).fetchone()
        return row is not None
