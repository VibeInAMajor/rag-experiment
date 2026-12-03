"""Content metadata invariants against fixture-owned disposable PostgreSQL databases."""

from collections.abc import AsyncIterator
from hashlib import sha256
from typing import Any
from uuid import uuid4

import psycopg
import pytest
import pytest_asyncio
from psycopg import sql
from psycopg.types.json import Jsonb

from apps.workbench.content.content_models import (
    ChunkEvidenceLink,
    ContentError,
    ContentRepresentation,
    ContentScope,
    DocumentAsset,
    DocumentElement,
    EvidenceReference,
    PreparedContent,
)
from apps.workbench.parsing.parser_registry import ElementKind
from apps.workbench.persistence.models import Chunk, Source, SourceVersion, Workspace, WorkspaceContext
from apps.workbench.postgres import db_migrations, postgres_content
from apps.workbench.postgres.postgres import PostgresPersistence
from apps.workbench.testing.database import DisposableDatabase

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="function")]
_CONTEXT = WorkspaceContext(workspace_id="development")
_FOREIGN = WorkspaceContext(workspace_id="foreign")
_BINARY = b"\x89PNG\r\n\x1a\nimmutable original evidence\x00\xff"
_CONTENT_COLUMNS = {
    "document_assets": (
        "workspace_id",
        "source_id",
        "version_id",
        "asset_id",
        "storage_ref",
        "content_sha256",
        "byte_length",
    ),
    "document_elements": ("workspace_id", "source_id", "version_id", "element_id"),
    "content_representations": (
        "workspace_id",
        "source_id",
        "version_id",
        "representation_id",
        "element_id",
        "asset_id",
    ),
    "evidence_references": (
        "workspace_id",
        "source_id",
        "version_id",
        "evidence_id",
        "element_id",
        "representation_id",
        "asset_id",
    ),
    "chunk_evidence_links": (
        "workspace_id",
        "source_id",
        "version_id",
        "chunk_id",
        "element_id",
        "representation_id",
        "evidence_id",
    ),
}


@pytest_asyncio.fixture(loop_scope="function")
async def content_repository(disposable_database: DisposableDatabase) -> AsyncIterator[PostgresPersistence]:
    """Create independent authorized scopes in a freshly migrated disposable database."""
    db_migrations.migrate(disposable_database.admin_dsn)
    repository = PostgresPersistence(disposable_database.app_dsn)
    await repository.start()
    try:
        for context in (_CONTEXT, _FOREIGN):
            await repository.create_workspace(
                context, Workspace(workspace_id=context.workspace_id, name="Content tests")
            )
        yield repository
    finally:
        await repository.close()


def _records(
    *, version_id: str = "version-original", workspace_id: str = "development", source_id: str = "source-original"
) -> tuple[Source, SourceVersion, list[Chunk], PreparedContent]:
    scope: dict[str, Any] = {"workspace_id": workspace_id, "source_id": source_id, "version_id": version_id}
    source = Source(workspace_id=workspace_id, source_id=source_id, title="Exact original")
    version = SourceVersion(**scope, content_hash=sha256(_BINARY).hexdigest())
    chunks = [
        Chunk(
            **scope,
            chunk_id=f"{version_id}-chunk-{index}",
            title=source.title,
            content="Immutable original evidence searchable term",
            content_hash=sha256(b"search").hexdigest(),
        )
        for index in range(2)
    ]
    asset = DocumentAsset(
        **scope,
        asset_id="original",
        content_sha256=version.content_hash,
        media_type="image/png",
        byte_length=len(_BINARY),
        storage_ref=uuid4().hex,
        storage_state="committed",
    )
    elements = (
        DocumentElement(
            **scope, element_id="occurrence", kind=ElementKind.HEADING, sequence=0, processing_revision="parser-r1"
        ),
        DocumentElement(
            **scope,
            element_id="child",
            parent_element_id="occurrence",
            kind=ElementKind.PARAGRAPH,
            sequence=1,
            processing_revision="parser-r1",
        ),
    )
    representations = (
        ContentRepresentation(
            **scope,
            representation_id="original-representation",
            element_id="occurrence",
            representation_kind="original_source",
            encoding="binary",
            content_type="image/png",
            asset_id=asset.asset_id,
            provenance_kind="direct_source",
            processor_id="original",
            processor_revision="r1",
        ),
        ContentRepresentation(
            **scope,
            representation_id="search-projection",
            element_id="occurrence",
            representation_kind="retrieval_projection",
            text="searchable observed text",
            provenance_kind="deterministic_parse",
            processor_id="parser",
            processor_revision="r1",
        ),
        ContentRepresentation(
            **scope,
            representation_id="inferred-description",
            element_id="occurrence",
            representation_kind="model_description",
            text="An unverified inferred claim",
            provenance_kind="model_inferred",
            status="unverified",
            verification_state="unverified",
            processor_id="fake-producer",
            processor_revision="r1",
        ),
    )
    evidence = EvidenceReference(
        **scope,
        evidence_id=f"{version_id}-evidence",
        element_id="occurrence",
        representation_id="original-representation",
        asset_id="original",
        processing_revision="parser-r1",
        integrity_hash=version.content_hash,
    )
    links = tuple(
        ChunkEvidenceLink(
            **scope,
            chunk_id=chunk.chunk_id,
            element_id="occurrence",
            representation_id="original-representation",
            evidence_id=evidence.evidence_id,
        )
        for chunk in chunks
    )
    return (
        source,
        version,
        chunks,
        PreparedContent(
            **scope,
            elements=elements,
            representations=representations,
            assets=(asset,),
            evidence_references=(evidence,),
            chunk_links=links,
        ),
    )


async def _publish(repository: PostgresPersistence, *, version_id: str = "version-original") -> PreparedContent:
    source, version, chunks, content = _records(version_id=version_id)
    await repository.publish_source(_CONTEXT, source=source, version=version, chunks=chunks, content=content)
    return content


async def test_multiple_representations_and_many_chunks_share_one_occurrence(
    content_repository: PostgresPersistence, disposable_database: DisposableDatabase
) -> None:
    """Distinct trust states round-trip while two existing chunks retain one occurrence identity."""
    repository = content_repository
    content = await _publish(repository)
    assert await repository.content_ready(_CONTEXT)
    resolved = await repository.get_evidence(
        _CONTEXT,
        source_id=content.source_id,
        version_id=content.version_id,
        evidence_id=content.evidence_references[0].evidence_id,
    )
    assert resolved.element == content.elements[0]
    assert resolved.asset == content.assets[0]
    assert resolved.representation == content.representations[0]
    for link in content.chunk_links:
        assert await repository.list_chunk_evidence(
            _CONTEXT, source_id=content.source_id, version_id=content.version_id, chunk_id=link.chunk_id
        ) == [resolved]
    with psycopg.connect(disposable_database.admin_dsn) as connection:
        rows = connection.execute(
            "SELECT record->>'representation_kind',record->>'verification_state' "
            "FROM workbench.content_representations ORDER BY representation_id"
        ).fetchall()
    assert rows == [
        ("model_description", "unverified"),
        ("original_source", "observed"),
        ("retrieval_projection", "observed"),
    ]
    assert len(await repository.lexical_search(_CONTEXT, query="searchable")) == 2


async def test_old_evidence_remains_exact_after_replacement_and_pool_restart(
    content_repository: PostgresPersistence, disposable_database: DisposableDatabase
) -> None:
    """Explicit historical reads survive reconnection and never redirect to the active replacement."""
    old = await _publish(content_repository)
    await _publish(content_repository, version_id="version-replacement")
    restarted = PostgresPersistence(disposable_database.app_dsn)
    await restarted.start()
    try:
        resolved = await restarted.get_evidence(
            _CONTEXT,
            source_id=old.source_id,
            version_id=old.version_id,
            evidence_id=old.evidence_references[0].evidence_id,
        )
        assert resolved.asset == old.assets[0]
        assert {hit.chunk.version_id for hit in await restarted.lexical_search(_CONTEXT, query="searchable")} == {
            "version-replacement"
        }
        with pytest.raises(ContentError, match="EVIDENCE_VERSION_MISMATCH"):
            await restarted.get_evidence(
                _CONTEXT,
                source_id=old.source_id,
                version_id="version-replacement",
                evidence_id=old.evidence_references[0].evidence_id,
            )
        with pytest.raises(ContentError, match="EVIDENCE_NOT_AVAILABLE"):
            await restarted.get_evidence(
                _FOREIGN,
                source_id=old.source_id,
                version_id=old.version_id,
                evidence_id=old.evidence_references[0].evidence_id,
            )
        assert (
            await restarted.list_chunk_evidence(
                _FOREIGN, source_id=old.source_id, version_id=old.version_id, chunk_id=old.chunk_links[0].chunk_id
            )
            == []
        )
    finally:
        await restarted.close()


async def test_sql_rls_and_immutable_guards_protect_all_content_records(
    content_repository: PostgresPersistence, disposable_database: DisposableDatabase
) -> None:
    """Forced RLS hides foreign records, and immutable triggers also protect privileged writes."""
    content = await _publish(content_repository)
    tables = (
        "document_assets",
        "document_elements",
        "content_representations",
        "evidence_references",
        "chunk_evidence_links",
    )
    with psycopg.connect(disposable_database.app_dsn) as connection:
        connection.execute("SELECT set_config('workbench.workspace_id','foreign',true)")
        for table in tables:
            assert connection.execute(f"SELECT count(*) FROM workbench.{table}").fetchone() == (0,)
    with (
        psycopg.connect(disposable_database.app_dsn) as connection,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):
        connection.execute("SELECT set_config('workbench.workspace_id','foreign',true)")
        asset = content.assets[0]
        connection.execute(
            "INSERT INTO workbench.document_assets(workspace_id,source_id,version_id,asset_id,storage_ref,"
            "content_sha256,byte_length,record) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)",
            (
                asset.workspace_id,
                asset.source_id,
                asset.version_id,
                "forbidden",
                uuid4().hex,
                asset.content_sha256,
                asset.byte_length,
                Jsonb(asset.model_dump(mode="json")),
            ),
        )
    for table in tables:
        with psycopg.connect(disposable_database.admin_dsn) as connection, pytest.raises(psycopg.errors.RaiseException):
            connection.execute(f"UPDATE workbench.{table} SET record=record")
        with psycopg.connect(disposable_database.admin_dsn) as connection, pytest.raises(psycopg.errors.RaiseException):
            connection.execute(f"DELETE FROM workbench.{table}")


async def test_foreign_or_unpublished_blob_cannot_be_claimed_by_cleanup(
    content_repository: PostgresPersistence,
) -> None:
    """Orphan collection requires a successful reference lookup in the exact owning workspace."""
    content = await _publish(content_repository)
    scope = ContentScope(workspace_id=content.workspace_id, source_id=content.source_id, version_id=content.version_id)
    assert await content_repository.asset_referenced(_CONTEXT, scope=scope, storage_ref=content.assets[0].storage_ref)
    assert not await content_repository.asset_referenced(_CONTEXT, scope=scope, storage_ref=uuid4().hex)
    with pytest.raises(ContentError, match="EVIDENCE_NOT_AVAILABLE"):
        await content_repository.asset_referenced(_FOREIGN, scope=scope, storage_ref=content.assets[0].storage_ref)


async def test_bad_chunk_link_rolls_back_replacement_without_changing_active_evidence(
    content_repository: PostgresPersistence, disposable_database: DisposableDatabase
) -> None:
    """A dangling chunk link rolls back the entire replacement and retains old active rows."""
    old = await _publish(content_repository)
    source, version, chunks, content = _records(version_id="version-invalid")
    links = (content.chunk_links[0].model_copy(update={"chunk_id": "missing-chunk"}),)
    invalid = content.model_copy(update={"chunk_links": links})
    with pytest.raises(ContentError, match="CONTENT_CONTRACT_VIOLATION"):
        await content_repository.publish_source(
            _CONTEXT, source=source, version=version, chunks=chunks, content=invalid
        )
    assert {hit.chunk.version_id for hit in await content_repository.lexical_search(_CONTEXT, query="searchable")} == {
        old.version_id
    }
    with psycopg.connect(disposable_database.admin_dsn) as connection:
        assert connection.execute(
            "SELECT count(*) FROM workbench.source_versions WHERE version_id='version-invalid'"
        ).fetchone() == (0,)
        assert connection.execute(
            "SELECT count(*) FROM workbench.document_assets WHERE version_id='version-invalid'"
        ).fetchone() == (0,)


async def test_sql_failure_after_graph_insert_rolls_back_version_and_all_links(
    content_repository: PostgresPersistence, disposable_database: DisposableDatabase, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failure after metadata insertion cannot leave a published source or partial evidence."""
    original = postgres_content.publish_content

    async def interrupted(*args: Any, **kwargs: Any) -> None:
        await original(*args, **kwargs)
        raise RuntimeError("simulated interruption before activation")

    monkeypatch.setattr(postgres_content, "publish_content", interrupted)
    with pytest.raises(RuntimeError, match="simulated interruption"):
        await _publish(content_repository)
    assert await content_repository.list_sources(_CONTEXT) == []
    with psycopg.connect(disposable_database.admin_dsn) as connection:
        assert connection.execute("SELECT count(*) FROM workbench.document_assets").fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM workbench.chunk_evidence_links").fetchone() == (0,)


async def test_disabled_content_guard_removes_readiness(
    content_repository: PostgresPersistence, disposable_database: DisposableDatabase
) -> None:
    """Discovery cannot certify content whose SQL immutability guards were disabled."""
    assert await content_repository.content_ready(_CONTEXT)
    with psycopg.connect(disposable_database.admin_dsn) as connection:
        connection.execute("ALTER TABLE workbench.document_assets DISABLE TRIGGER immutable_content_record")
    assert not await content_repository.content_ready(_CONTEXT)
    assert not db_migrations.migration_status(disposable_database.admin_dsn).compatible


async def test_sql_composite_keys_reject_cross_source_elements_and_cross_occurrence_evidence(
    content_repository: PostgresPersistence, disposable_database: DisposableDatabase
) -> None:
    """SQL independently prevents cross-source and cross-occurrence links even inside one workspace."""
    content = await _publish(content_repository)
    source, version, chunks, _ = _records(source_id="another-source", version_id="another-version")
    await content_repository.publish_source(_CONTEXT, source=source, version=version, chunks=chunks)
    representation = content.representations[0].model_copy(
        update={
            "source_id": source.source_id,
            "version_id": version.version_id,
            "asset_id": None,
            "text": "direct text",
            "encoding": "utf-8",
        }
    )
    with (
        psycopg.connect(disposable_database.admin_dsn) as connection,
        pytest.raises(psycopg.errors.ForeignKeyViolation),
    ):
        connection.execute(
            "INSERT INTO workbench.content_representations(workspace_id,source_id,version_id,representation_id,"
            "element_id,record) VALUES(%s,%s,%s,%s,%s,%s)",
            (
                representation.workspace_id,
                representation.source_id,
                representation.version_id,
                representation.representation_id,
                representation.element_id,
                Jsonb(representation.model_dump(mode="json")),
            ),
        )
    evidence = content.evidence_references[0].model_copy(
        update={"evidence_id": "wrong-occurrence", "element_id": "child"}
    )
    with (
        psycopg.connect(disposable_database.admin_dsn) as connection,
        pytest.raises(psycopg.errors.ForeignKeyViolation),
    ):
        connection.execute(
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


async def test_sql_inferred_record_cannot_claim_observed_ready_status(
    content_repository: PostgresPersistence, disposable_database: DisposableDatabase
) -> None:
    """The SQL contract independently refuses a model inference promoted to observed source truth."""
    content = await _publish(content_repository)
    inferred = content.representations[2].model_copy(
        update={"representation_id": "promoted-inference", "verification_state": "observed", "status": "ready"}
    )
    with psycopg.connect(disposable_database.admin_dsn) as connection, pytest.raises(psycopg.errors.CheckViolation):
        connection.execute(
            "INSERT INTO workbench.content_representations(workspace_id,source_id,version_id,representation_id,"
            "element_id,record) VALUES(%s,%s,%s,%s,%s,%s)",
            (
                inferred.workspace_id,
                inferred.source_id,
                inferred.version_id,
                inferred.representation_id,
                inferred.element_id,
                Jsonb(inferred.model_dump(mode="json")),
            ),
        )


def _insert_raw_record(
    connection: psycopg.Connection[Any], *, table: str, envelope: dict[str, Any], payload: dict[str, Any]
) -> None:
    columns = (*_CONTENT_COLUMNS[table], "record")
    query = sql.SQL("INSERT INTO workbench.{}({}) VALUES({})").format(
        sql.Identifier(table),
        sql.SQL(",").join(sql.Identifier(name) for name in columns),
        sql.SQL(",").join(sql.Placeholder() for _ in columns),
    )
    connection.execute(query, (*[envelope[name] for name in _CONTENT_COLUMNS[table]], Jsonb(payload)))


async def test_app_sql_missing_json_identity_is_rejected_in_every_content_table(
    content_repository: PostgresPersistence, disposable_database: DisposableDatabase
) -> None:
    """Missing JSON identities fail CHECK rather than passing SQL's three-valued null semantics."""
    content = await _publish(content_repository)
    records = dict(
        zip(
            _CONTENT_COLUMNS,
            (
                content.assets[0],
                content.elements[0],
                content.representations[0],
                content.evidence_references[0],
                content.chunk_links[0],
            ),
            strict=True,
        )
    )
    for table, record in records.items():
        envelope = record.model_dump(mode="json")
        for key in ("workspace_id", "source_id", "version_id", _CONTENT_COLUMNS[table][3]):
            payload = {name: value for name, value in envelope.items() if name != key}
            with (
                psycopg.connect(disposable_database.app_dsn) as connection,
                pytest.raises(psycopg.errors.CheckViolation),
            ):
                connection.execute("SELECT set_config('workbench.workspace_id','development',true)")
                _insert_raw_record(connection, table=table, envelope=envelope, payload=payload)


async def test_app_sql_cannot_omit_trust_fields_or_disguise_model_descriptions(
    content_repository: PostgresPersistence, disposable_database: DisposableDatabase
) -> None:
    """Direct SQL cannot omit inference trust markers or label generated claims as observed source."""
    content = await _publish(content_repository)
    original = content.representations[2].model_dump(mode="json")
    variants = []
    for omitted in ("provenance_kind", "verification_state", "status", "representation_kind"):
        variants.append({key: value for key, value in original.items() if key != omitted})
    variants.append(
        {**original, "provenance_kind": "direct_source", "verification_state": "observed", "status": "ready"}
    )
    variants.append({**original, "representation_kind": "original_source"})
    for payload in variants:
        with psycopg.connect(disposable_database.app_dsn) as connection, pytest.raises(psycopg.errors.CheckViolation):
            connection.execute("SELECT set_config('workbench.workspace_id','development',true)")
            _insert_raw_record(connection, table="content_representations", envelope=original, payload=payload)


async def test_evidence_freezes_source_version_identity_and_hash_but_allows_metadata(
    content_repository: PostgresPersistence, disposable_database: DisposableDatabase
) -> None:
    """Bound original hashes and identities stay immutable while existing metadata/status paths remain valid."""
    content = await _publish(content_repository)
    for field, value in (
        ("workspace_id", "foreign"),
        ("source_id", "changed-source"),
        ("version_id", "changed-version"),
        ("content_hash", "0" * 64),
    ):
        with psycopg.connect(disposable_database.app_dsn) as connection, pytest.raises(psycopg.errors.RaiseException):
            connection.execute("SELECT set_config('workbench.workspace_id','development',true)")
            connection.execute(
                sql.SQL(
                    "UPDATE workbench.source_versions SET {}=%s WHERE workspace_id=%s "
                    "AND source_id=%s AND version_id=%s"
                ).format(sql.Identifier(field)),
                (value, content.workspace_id, content.source_id, content.version_id),
            )
    await _publish(content_repository, version_id="version-after-freeze")
    with psycopg.connect(disposable_database.app_dsn) as connection:
        connection.execute("SELECT set_config('workbench.workspace_id','development',true)")
        updated = connection.execute(
            "UPDATE workbench.source_versions SET metadata=metadata || '{\"registration_hint\":true}'::jsonb,"
            "updated_at=clock_timestamp() WHERE workspace_id=%s AND source_id=%s "
            "AND version_id=%s RETURNING content_hash",
            (content.workspace_id, content.source_id, content.version_id),
        ).fetchone()
        assert updated == (sha256(_BINARY).hexdigest(),)
    assert (
        await content_repository.get_evidence(
            _CONTEXT,
            source_id=content.source_id,
            version_id=content.version_id,
            evidence_id=content.evidence_references[0].evidence_id,
        )
    ).asset == content.assets[0]


async def test_disabled_source_version_guard_removes_content_readiness(
    content_repository: PostgresPersistence, disposable_database: DisposableDatabase
) -> None:
    """Readiness requires the original-version guard as well as immutable metadata tables."""
    assert await content_repository.content_ready(_CONTEXT)
    with psycopg.connect(disposable_database.admin_dsn) as connection:
        connection.execute("ALTER TABLE workbench.source_versions DISABLE TRIGGER immutable_evidence_source_version")
    assert not await content_repository.content_ready(_CONTEXT)
    assert not db_migrations.migration_status(disposable_database.admin_dsn).compatible


async def test_version_history_pages_and_exact_originals_remain_scoped(
    content_repository: PostgresPersistence, disposable_database: DisposableDatabase
) -> None:
    """Current and previous versions page without exposing staged rows or redirecting original lookups."""
    old = await _publish(content_repository)
    source, version, chunks, newer = _records(version_id="version-newer")
    chunks = [chunk.model_copy(update={"title": "renamed.py"}) for chunk in chunks]
    await content_repository.publish_source(_CONTEXT, source=source, version=version, chunks=chunks, content=newer)
    with psycopg.connect(disposable_database.admin_dsn) as connection:
        connection.execute(
            "INSERT INTO workbench.source_versions(workspace_id,source_id,version_id,content_hash) "
            "VALUES('development','source-original','not-published',%s)",
            ("a" * 64,),
        )
    first = await content_repository.list_source_versions(_CONTEXT, source_id=source.source_id, limit=1)
    assert [(item.version_id, item.status) for item in first.items] == [("version-newer", "active")]
    assert first.next_after_version_id == "version-newer"
    second = await content_repository.list_source_versions(
        _CONTEXT, source_id=source.source_id, limit=1, after_version_id=first.next_after_version_id
    )
    assert [(item.version_id, item.status) for item in second.items] == [(old.version_id, "superseded")]
    assert second.next_after_version_id is None
    assert "original_asset" not in first.model_dump_json()
    original = await content_repository.get_version_original(
        _CONTEXT, source_id=source.source_id, version_id=old.version_id
    )
    assert original.asset == old.assets[0] and original.filename == "Exact original"
    replacement = await content_repository.get_version_original(
        _CONTEXT, source_id=source.source_id, version_id=newer.version_id
    )
    assert replacement.asset == newer.assets[0] and replacement.filename == "renamed.py"
    with pytest.raises(ContentError, match="EVIDENCE_NOT_AVAILABLE"):
        await content_repository.get_version_original(_FOREIGN, source_id=source.source_id, version_id=old.version_id)
    with pytest.raises(ContentError, match="EVIDENCE_NOT_AVAILABLE"):
        await content_repository.list_source_versions(_FOREIGN, source_id=source.source_id)
    with pytest.raises(ContentError, match="EVIDENCE_VERSION_MISMATCH"):
        await content_repository.list_source_versions(
            _CONTEXT, source_id=source.source_id, after_version_id="foreign-anchor"
        )


async def test_version_pagination_orders_equal_timestamps_and_keeps_missing_original_honest(
    content_repository: PostgresPersistence, disposable_database: DisposableDatabase
) -> None:
    """An immutable ID tie breaker prevents duplicate/missing rows, while old snippets do not become originals."""
    for version_id in ("version-a", "version-c", "version-b"):
        source, version, chunks, _ = _records(version_id=version_id)
        await content_repository.publish_source(_CONTEXT, source=source, version=version, chunks=chunks)
    with psycopg.connect(disposable_database.admin_dsn) as connection:
        connection.execute("UPDATE workbench.source_versions SET created_at='2026-12-03T00:00:00Z'")
    versions: list[str] = []
    after = None
    while True:
        page = await content_repository.list_source_versions(
            _CONTEXT, source_id="source-original", limit=1, after_version_id=after
        )
        versions.extend(item.version_id for item in page.items)
        assert all(item.original_asset is None and not item.original_available for item in page.items)
        after = page.next_after_version_id
        if after is None:
            break
    assert versions == ["version-c", "version-b", "version-a"]
    with pytest.raises(ContentError, match="EVIDENCE_NOT_AVAILABLE"):
        await content_repository.get_version_original(_CONTEXT, source_id="source-original", version_id="version-b")


async def test_derived_asset_is_never_selected_as_a_version_original(content_repository: PostgresPersistence) -> None:
    """Even a matching hash cannot promote an explicitly derived asset to the uploaded original."""
    source, version, chunks, content = _records()
    derived = content.assets[0].model_copy(update={"retention_class": "derived"})
    content = content.model_copy(update={"assets": (derived,)})
    await content_repository.publish_source(_CONTEXT, source=source, version=version, chunks=chunks, content=content)
    page = await content_repository.list_source_versions(_CONTEXT, source_id=source.source_id)
    assert page.items[0].original_asset is None
    with pytest.raises(ContentError, match="EVIDENCE_NOT_AVAILABLE"):
        await content_repository.get_version_original(
            _CONTEXT, source_id=source.source_id, version_id=version.version_id
        )
