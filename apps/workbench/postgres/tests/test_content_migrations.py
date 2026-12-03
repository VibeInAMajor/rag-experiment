"""Populated pre-content schemas upgrade without rewriting existing records."""

import psycopg
import pytest
from alembic import command
from sqlalchemy import text

from apps.workbench.persistence.models import WorkspaceContext
from apps.workbench.postgres import db_migrations
from apps.workbench.postgres.db_seed import seed_development
from apps.workbench.postgres.postgres import PostgresPersistence
from apps.workbench.testing.database import DisposableDatabase

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="function")]


async def test_populated_ingestion_schema_upgrades_without_original_fabrication(
    disposable_database: DisposableDatabase,
) -> None:
    """Add content metadata to populated 0002 while preserving old chunks without fabricated assets."""
    database = disposable_database
    with db_migrations._connection(database.admin_dsn, transaction=True) as connection:
        db_migrations._ensure_role(connection)
        connection.execute(text("CREATE SCHEMA workbench"))
        command.upgrade(db_migrations._configuration(connection), "0002")
        db_migrations._grant_application(connection)
    context = WorkspaceContext(workspace_id="development")
    repository = PostgresPersistence(database.app_dsn, snapshot_mode="legacy")
    await repository.start()
    try:
        await seed_development(repository)
        before = await repository.corpus_snapshot(context)
        assert not await repository.content_ready(context)
        history = await repository.list_source_versions(context, source_id=before.documents[0].source_id)
        assert len(history.items) == 1
        assert history.items[0].original_asset is None and not history.items[0].original_available
    finally:
        await repository.close()
    checksums = {revision: db_migrations.migration_checksum(revision=revision) for revision in ("0001", "0002")}
    upgraded = db_migrations.migrate(database.admin_dsn)
    assert upgraded.compatible and upgraded.revision == "0006"
    assert db_migrations.migrate(database.admin_dsn) == upgraded
    assert checksums == {revision: db_migrations.migration_checksum(revision=revision) for revision in checksums}
    repository = PostgresPersistence(database.app_dsn)
    await repository.start()
    try:
        after = await repository.corpus_snapshot(context)
        assert after.documents == before.documents
        assert after.chunk_count == before.chunk_count
        assert await repository.content_ready(context)
        assert await repository.lexical_search(context, query="retention")
    finally:
        await repository.close()
    with psycopg.connect(database.admin_dsn) as connection:
        assert connection.execute("SELECT count(*) FROM workbench.document_assets").fetchone() == (0,)
        assert connection.execute("SELECT count(*) FROM workbench.chunk_evidence_links").fetchone() == (0,)
