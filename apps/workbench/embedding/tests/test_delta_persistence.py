"""Version-delta invariants through real PostgreSQL and the existing worker; vectors are test-only."""

import hashlib
import json
from collections.abc import Callable
from math import hypot
from random import Random
from time import perf_counter
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql

from apps.workbench.embedding.embedding import EmbeddingErrorCode, EmbeddingProfile
from apps.workbench.embedding.embedding_ingestion import EmbeddingIngestionService
from apps.workbench.embedding.embedding_jobs import (
    EmbeddingCandidate,
    EmbeddingCoverage,
    EmbeddingOwnershipLost,
    EmbeddingWrite,
)
from apps.workbench.embedding.tests import test_embedding_persistence as _database
from apps.workbench.embedding.tests.test_embedding_ingestion import _Counter, _profile, _Provider
from apps.workbench.persistence.models import (
    Chunk,
    CorpusNotReady,
    IngestionJob,
    InvalidEmbedding,
    RecordConflict,
    Source,
    SourceVersion,
    WorkspaceContext,
)
from apps.workbench.postgres.postgres import PostgresPersistence
from apps.workbench.testing.database import DisposableDatabase

embedding_repository = _database.embedding_repository
pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="function")]
_CONTEXT = WorkspaceContext(workspace_id="development", trace_id="delta-persistence-test")
_FOREIGN = WorkspaceContext(workspace_id="foreign", trace_id="delta-foreign-test")


def _sha(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


async def _publish_prepared(
    repository: PostgresPersistence,
    texts: tuple[str, ...],
    *,
    context: WorkspaceContext = _CONTEXT,
    previous: IngestionJob | None = None,
    normalization: str = "utf8-exact-r1",
    line_shift: int = 0,
) -> IngestionJob:
    """Exercise the real reservation/publication seam with explicitly synthetic prepared chunks."""
    original = ("# Comment\n" * line_shift) + "\n".join(texts)
    async with repository.reserve_ingestion(
        context,
        idempotency_key=uuid4().hex,
        request_fingerprint=_sha(original + normalization),
        source_content_sha256=_sha(original),
        source_id=previous.source_id if previous is not None else None,
        expected_active_version_id=previous.effective_version_id if previous is not None else None,
    ) as reservation:
        owner = reservation.owner_token
        assert owner is not None
        for stage in ("parsing", "chunking", "publishing"):
            await repository.transition_ingestion(
                context, job_id=reservation.job.job_id, owner_token=owner, stage=stage
            )
        source = Source(
            workspace_id=context.workspace_id, source_id=reservation.job.source_id, title="Delta evidence.md"
        )
        version = SourceVersion(
            workspace_id=context.workspace_id,
            source_id=source.source_id,
            version_id=reservation.job.reserved_version_id,
            content_hash=_sha(original),
            metadata={
                "processing_profile_fingerprint": _sha(normalization),
                "normalization_policy": normalization,
                "parser_revision": "synthetic-parser-r1",
            },
        )
        chunks = [
            Chunk(
                workspace_id=context.workspace_id,
                source_id=source.source_id,
                version_id=version.version_id,
                chunk_id=f"{version.version_id}-{index:04}",
                title=source.title,
                content=text,
                content_hash=_sha(text),
                metadata={"ordinal": index, "line_start": index + 1 + line_shift, "line_end": index + 1 + line_shift},
            )
            for index, text in enumerate(texts)
        ]
        return await repository.complete_ingestion_with_publication(
            context,
            job_id=reservation.job.job_id,
            owner_token=owner,
            source=source,
            version=version,
            chunks=chunks,
            stages=[],
        )


async def _drain_source(
    worker: EmbeddingIngestionService, publication: IngestionJob, *, context: WorkspaceContext = _CONTEXT
) -> None:
    assert publication.effective_version_id is not None
    for _ in range(256):
        if not await worker.process_one(
            context, source_id=publication.source_id, version_id=publication.effective_version_id
        ):
            return
    raise AssertionError("The bounded source-specific fixture did not drain")


async def test_one_edit_in_hundred_chunks_reuses_ninety_nine_vectors_and_new_provenance(
    embedding_repository: PostgresPersistence, disposable_database: DisposableDatabase
) -> None:
    """Exact input reuse avoids 99 inferences while every result points to the new version and line positions."""
    repository, profile = embedding_repository, _profile()
    await repository.register_embedding_profile(_CONTEXT, profile)
    original = tuple(f"Evidence paragraph {index:03} retains independent provenance." for index in range(100))
    first = await _publish_prepared(repository, original)
    provider = _Provider(profile)
    worker = EmbeddingIngestionService(repository, provider, profile=profile, counter=_Counter())
    await _drain_source(worker, first)
    before = worker.statistics()
    ready = await repository.embedding_coverage(_CONTEXT, profile)
    assert ready.ready and before["generated_inputs"] == 100
    changed = (*original[:42], "A changed definition replaces paragraph 042.", *original[43:])
    second = await _publish_prepared(repository, changed, previous=first, line_shift=1)
    previous = await repository.previous_source_chunks(
        _CONTEXT, source_id=second.source_id, current_version_id=second.effective_version_id or ""
    )
    assert len(previous) == 100 and {item.version_id for item in previous} == {first.effective_version_id}
    with pytest.raises(RecordConflict):
        await repository.previous_source_chunks(
            _CONTEXT, source_id=second.source_id, current_version_id=second.effective_version_id or "", limit=99
        )
    assert not (await repository.embedding_coverage(_CONTEXT, profile)).ready
    await _drain_source(worker, second)
    after = worker.statistics()
    assert after["generated_inputs"] - before["generated_inputs"] == 1
    assert after["reused_chunks"] - before["reused_chunks"] == 99
    final = await repository.embedding_coverage(_CONTEXT, profile)
    assert final.ready and final.ready_embeddings == 100 and final.index_generation != ready.index_generation
    hits = await repository.exact_embedding_search(_CONTEXT, profile, (1.0,) + (0.0,) * 31, limit=100)
    assert len(hits) == 100 and len({hit.chunk_id for hit in hits}) == 100
    assert {hit.version_id for hit in hits} == {second.effective_version_id}
    with psycopg.connect(disposable_database.admin_dsn) as connection:
        assert connection.execute("SELECT count(*) FROM workbench.embedding_vectors").fetchone() == (101,)
        assert connection.execute("SELECT count(*) FROM workbench.embedding_generations").fetchone() == (2,)
        rows = connection.execute(
            "SELECT (c.metadata->>'line_start')::integer,m.expected_content_hash=c.content_hash "
            "FROM workbench.chunks c JOIN workbench.chunk_embeddings m USING(workspace_id,chunk_id) "
            'WHERE c.workspace_id=%s AND c.version_id=%s ORDER BY c.chunk_id COLLATE "C"',
            (_CONTEXT.workspace_id, second.effective_version_id),
        ).fetchall()
        assert rows == [(index + 2, True) for index in range(100)]


async def test_duplicate_add_remove_keeps_independent_occurrences_and_physical_values(
    embedding_repository: PostgresPersistence, disposable_database: DisposableDatabase
) -> None:
    """One shared vector may serve distinct same-tenant occurrences, without sharing citation identities."""
    repository, profile = embedding_repository, _profile()
    await repository.register_embedding_profile(_CONTEXT, profile)
    first = await _publish_prepared(repository, ("Repeated paragraph", "Independent paragraph"))
    provider = _Provider(profile)
    worker = EmbeddingIngestionService(repository, provider, profile=profile, counter=_Counter())
    await _drain_source(worker, first)
    added = await _publish_prepared(
        repository, ("Repeated paragraph", "Repeated paragraph", "Independent paragraph"), previous=first
    )
    await _drain_source(worker, added)
    assert worker.statistics()["generated_inputs"] == 2 and worker.statistics()["reused_chunks"] == 3
    hits = await repository.exact_embedding_search(_CONTEXT, profile, (1.0,) + (0.0,) * 31)
    assert len(hits) == len({hit.chunk_id for hit in hits}) == 3
    removed = await _publish_prepared(repository, ("Repeated paragraph", "Independent paragraph"), previous=added)
    await _drain_source(worker, removed)
    assert worker.statistics()["generated_inputs"] == 2
    with psycopg.connect(disposable_database.admin_dsn) as connection:
        assert connection.execute("SELECT count(*) FROM workbench.embedding_vectors").fetchone() == (2,)
        assert connection.execute(
            "SELECT count(*) FROM workbench.chunk_embeddings WHERE version_id=%s", (removed.effective_version_id,)
        ).fetchone() == (2,)


async def test_source_scope_targets_only_the_observed_queue_and_exact_predecessor(
    embedding_repository: PostgresPersistence, disposable_database: DisposableDatabase
) -> None:
    """Targeted scheduling never claims unrelated jobs or infers a predecessor from coincidentally equal bytes."""
    repository, profile = embedding_repository, _profile()
    first = await _publish_prepared(repository, ("Same source bytes",))
    unrelated = await _publish_prepared(repository, ("Same source bytes",))
    await repository.register_embedding_profile(_CONTEXT, profile)
    assert (
        await repository.enqueue_embedding_backfill(
            _CONTEXT, profile, source_id=first.source_id, version_id=first.effective_version_id
        )
        == 1
    )
    assert (
        await repository.lease_embedding_job(
            _CONTEXT, profile, source_id=unrelated.source_id, version_id=unrelated.effective_version_id
        )
        is None
    )
    job = await repository.lease_embedding_job(
        _CONTEXT, profile, source_id=first.source_id, version_id=first.effective_version_id
    )
    assert job is not None and job.source_id == first.source_id
    assert (
        await repository.previous_source_chunks(
            _CONTEXT, source_id=unrelated.source_id, current_version_id=unrelated.effective_version_id or ""
        )
        == ()
    )
    with pytest.raises(EmbeddingOwnershipLost):
        await repository.previous_source_chunks(
            _FOREIGN, source_id=first.source_id, current_version_id=first.effective_version_id or ""
        )
    with pytest.raises(RecordConflict):
        await repository.lease_embedding_job(_CONTEXT, profile, source_id=first.source_id)
    with pytest.raises(RecordConflict):
        await repository.enqueue_embedding_backfill(_CONTEXT, profile, version_id=first.effective_version_id)
    with psycopg.connect(disposable_database.admin_dsn) as connection:
        assert connection.execute(
            "SELECT count(*) FROM workbench.embedding_jobs WHERE source_id=%s", (unrelated.source_id,)
        ).fetchone() == (0,)


async def test_normalization_and_foreign_tenant_never_reuse_incompatible_vectors(
    embedding_repository: PostgresPersistence,
) -> None:
    """Equal text requires the same normalization namespace and workspace, independently from content hashes."""
    repository, profile = embedding_repository, _profile()
    for context in (_CONTEXT, _FOREIGN):
        await repository.register_embedding_profile(context, profile)
    texts = ("Same first input", "Same second input")
    first = await _publish_prepared(repository, texts)
    provider = _Provider(profile)
    worker = EmbeddingIngestionService(repository, provider, profile=profile, counter=_Counter())
    await _drain_source(worker, first)
    normalized = await _publish_prepared(repository, texts, previous=first, normalization="utf8-exact-r2")
    await _drain_source(worker, normalized)
    assert worker.statistics()["generated_inputs"] == 4 and worker.statistics()["reused_chunks"] == 0
    foreign = await _publish_prepared(repository, texts, context=_FOREIGN)
    foreign_worker = EmbeddingIngestionService(repository, provider, profile=profile, counter=_Counter())
    await _drain_source(foreign_worker, foreign, context=_FOREIGN)
    assert foreign_worker.statistics()["generated_inputs"] == 2 and foreign_worker.statistics()["reused_chunks"] == 0


async def test_model_failure_preserves_old_generation_and_restart_resumes_partial_new_work(
    embedding_repository: PostgresPersistence, disposable_database: DisposableDatabase
) -> None:
    """A partial new version is never dense-ready; durable vectors and the prior immutable generation survive."""
    repository, profile = embedding_repository, _profile()
    await repository.register_embedding_profile(_CONTEXT, profile)
    texts = tuple(f"Stable input {index}" for index in range(12))
    first = await _publish_prepared(repository, texts)
    provider = _Provider(profile)
    worker = EmbeddingIngestionService(repository, provider, profile=profile, counter=_Counter())
    await _drain_source(worker, first)
    original_coverage = await repository.embedding_coverage(_CONTEXT, profile)
    changed = await _publish_prepared(repository, (*texts[:8], "New definition", *texts[9:]), previous=first)
    assert await worker.process_one(_CONTEXT, source_id=changed.source_id, version_id=changed.effective_version_id)
    provider.error = EmbeddingErrorCode.MODEL_UNAVAILABLE
    assert await worker.process_one(_CONTEXT, source_id=changed.source_id, version_id=changed.effective_version_id)
    coverage = await repository.embedding_coverage(_CONTEXT, profile)
    assert not coverage.ready and coverage.ready_embeddings == 8
    with pytest.raises(CorpusNotReady):
        await repository.exact_embedding_search(_CONTEXT, profile, (1.0,) + (0.0,) * 31)
    with psycopg.connect(disposable_database.admin_dsn) as connection:
        assert connection.execute("SELECT index_generation FROM workbench.embedding_generations").fetchall() == [
            (original_coverage.index_generation,)
        ]
        connection.execute(
            "UPDATE workbench.embedding_jobs SET available_at=clock_timestamp() WHERE version_id=%s",
            (changed.effective_version_id,),
        )
    provider.error = None
    restarted = EmbeddingIngestionService(repository, provider, profile=profile, counter=_Counter())
    await _drain_source(restarted, changed)
    assert restarted.statistics()["generated_inputs"] == 1 and restarted.statistics()["reused_chunks"] == 3
    assert (await repository.embedding_coverage(_CONTEXT, profile)).ready


async def test_corrupted_physical_vector_is_a_miss_and_cannot_be_republished(
    embedding_repository: PostgresPersistence, disposable_database: DisposableDatabase
) -> None:
    """Explicit administrator corruption cannot turn an existing cache key into optimistic valid coverage."""
    repository, profile = embedding_repository, _profile()
    await repository.register_embedding_profile(_CONTEXT, profile)
    publication = await _publish_prepared(repository, ("Original evidence",))
    provider = _Provider(profile)
    worker = EmbeddingIngestionService(repository, provider, profile=profile, counter=_Counter())
    await _drain_source(worker, publication)
    with psycopg.connect(disposable_database.admin_dsn) as connection:
        constraints = connection.execute(
            "SELECT conname FROM pg_constraint WHERE conrelid='workbench.embedding_vectors'::regclass "
            "AND contype='c' AND pg_get_constraintdef(oid) LIKE '%%vector_norm%%'"
        ).fetchall()
        assert len(constraints) == 1
        connection.execute(
            sql.SQL("ALTER TABLE workbench.embedding_vectors DROP CONSTRAINT {}").format(
                sql.Identifier(constraints[0][0])
            )
        )
        connection.execute("ALTER TABLE workbench.embedding_vectors DISABLE TRIGGER immutable_embedding_vector")
        connection.execute(
            "UPDATE workbench.embedding_vectors SET vector=%s::vector", ("[2," + ",".join(["0"] * 31) + "]",)
        )
        connection.execute("ALTER TABLE workbench.embedding_vectors ENABLE TRIGGER immutable_embedding_vector")
        key = connection.execute("SELECT processing_digest,input_hash FROM workbench.embedding_vectors").fetchone()
        assert key is not None
    assert await repository.lookup_embedding_cache(_CONTEXT, profile, keys=(key,)) == {}
    assert not (await repository.embedding_coverage(_CONTEXT, profile)).ready
    assert (
        await repository.enqueue_embedding_backfill(
            _CONTEXT, profile, source_id=publication.source_id, version_id=publication.effective_version_id
        )
        == 1
    )
    with pytest.raises(InvalidEmbedding):
        await worker.process_one(_CONTEXT, source_id=publication.source_id, version_id=publication.effective_version_id)
    assert len(provider.requests) == 2
    assert not (await repository.embedding_coverage(_CONTEXT, profile)).ready


async def test_missing_physical_vector_requires_inference_and_repairs_complete_coverage(
    embedding_repository: PostgresPersistence, disposable_database: DisposableDatabase
) -> None:
    """A durable key without its physical row never counts as reuse; the remaining compatible vector still does."""
    repository, profile = embedding_repository, _profile()
    await repository.register_embedding_profile(_CONTEXT, profile)
    publication = await _publish_prepared(repository, ("First retained input", "Second retained input"))
    provider = _Provider(profile)
    worker = EmbeddingIngestionService(repository, provider, profile=profile, counter=_Counter())
    await _drain_source(worker, publication)
    with psycopg.connect(disposable_database.admin_dsn) as connection:
        key = connection.execute(
            "SELECT processing_digest,input_hash FROM workbench.chunk_embeddings "
            "WHERE version_id=%s ORDER BY chunk_id LIMIT 1",
            (publication.effective_version_id,),
        ).fetchone()
        assert key is not None
        connection.execute(
            "DELETE FROM workbench.embedding_vectors WHERE workspace_id=%s AND profile_fingerprint=%s "
            "AND processing_digest=%s AND input_hash=%s",
            (_CONTEXT.workspace_id, profile.fingerprint, *key),
        )
    assert await repository.lookup_embedding_cache(_CONTEXT, profile, keys=(key,)) == {}
    assert not (await repository.embedding_coverage(_CONTEXT, profile)).ready
    assert (
        await repository.enqueue_embedding_backfill(
            _CONTEXT, profile, source_id=publication.source_id, version_id=publication.effective_version_id
        )
        == 1
    )
    await _drain_source(worker, publication)
    assert worker.statistics()["generated_inputs"] == 3 and worker.statistics()["reused_chunks"] == 1
    assert (await repository.embedding_coverage(_CONTEXT, profile)).ready


def _synthetic_dense_writes(
    candidates: tuple[EmbeddingCandidate, ...], vector: tuple[float, ...]
) -> tuple[EmbeddingWrite, ...]:
    return tuple(
        EmbeddingWrite(
            source_id=item.source_id,
            version_id=item.version_id,
            chunk_id=item.chunk_id,
            expected_content_hash=item.content_hash,
            processing_digest="f" * 64,
            input_hash=_sha(item.content),
            vector=vector,
        )
        for item in candidates
    )


async def _measured_coverage(
    repository: PostgresPersistence, profile: EmbeddingProfile, measurements: dict[str, float], phase: str
) -> EmbeddingCoverage:
    started = perf_counter()
    coverage = await repository.embedding_coverage(_CONTEXT, profile)
    measurements[phase] = round((perf_counter() - started) * 1000, 3)
    return coverage


async def test_fresh_dense_source_point_lookups_keep_all_coverage_gates_with_default_timeout(
    embedding_repository: PostgresPersistence,
    disposable_database: DisposableDatabase,
    record_testsuite_property: Callable[[str, object], None],
) -> None:
    """Fresh RLS plans must not repeatedly normalize a dense namespace for each unmatched new chunk."""
    repository, profile = embedding_repository, _profile(dimensions=2560)
    assert repository._statement_timeout_ms == 3000
    await repository.register_embedding_profile(_CONTEXT, profile)
    rng = Random(42)
    dense = tuple(rng.uniform(-1, 1) for _ in range(profile.dimensions))
    norm = hypot(*dense)
    vector = tuple(value / norm for value in dense)
    texts = tuple(f"Dense synthetic evidence {index}" for index in range(100))
    first = await _publish_prepared(repository, texts)
    job = await repository.lease_embedding_job(_CONTEXT, profile)
    assert job is not None
    page = await repository.embedding_job_chunks(_CONTEXT, job, limit=128)
    await repository.commit_embedding_batch(
        _CONTEXT, job, profile, records=_synthetic_dense_writes(page, vector), cursor=page[-1].chunk_id, complete=True
    )
    measurements: dict[str, float] = {}
    assert (await _measured_coverage(repository, profile, measurements, "baseline100")).ready
    updated = await _publish_prepared(repository, (*texts[:42], "Changed dense evidence", *texts[43:]), previous=first)
    empty = await _measured_coverage(repository, profile, measurements, "new_version_zero_mapped")
    assert empty.eligible_active_chunks == 100 and empty.ready_embeddings == 0 and not empty.ready
    job = await repository.lease_embedding_job(
        _CONTEXT, profile, source_id=updated.source_id, version_id=updated.effective_version_id
    )
    assert job is not None
    page = await repository.embedding_job_chunks(_CONTEXT, job, limit=16)
    job = await repository.commit_embedding_batch(
        _CONTEXT, job, profile, records=_synthetic_dense_writes(page, vector), cursor=page[-1].chunk_id
    )
    partial = await _measured_coverage(repository, profile, measurements, "new_version_16_mapped")
    assert partial.ready_embeddings == 16 and not partial.ready
    with pytest.raises(RecordConflict):
        await repository.commit_embedding_batch(_CONTEXT, job, profile, records=(), cursor=job.cursor, complete=True)
    page = await repository.embedding_job_chunks(_CONTEXT, job, limit=128)
    await repository.commit_embedding_batch(
        _CONTEXT, job, profile, records=_synthetic_dense_writes(page, vector), cursor=page[-1].chunk_id, complete=True
    )
    assert (await _measured_coverage(repository, profile, measurements, "new_version_complete")).ready
    with psycopg.connect(disposable_database.admin_dsn) as connection:
        key = connection.execute(
            "SELECT processing_digest,input_hash FROM workbench.chunk_embeddings "
            "WHERE version_id=%s ORDER BY chunk_id LIMIT 1",
            (updated.effective_version_id,),
        ).fetchone()
        assert key is not None
        connection.execute(
            "DELETE FROM workbench.embedding_vectors WHERE workspace_id=%s AND profile_fingerprint=%s "
            "AND processing_digest=%s AND input_hash=%s",
            (_CONTEXT.workspace_id, profile.fingerprint, *key),
        )
    assert not (await _measured_coverage(repository, profile, measurements, "missing_physical")).ready
    assert (
        await repository.enqueue_embedding_backfill(
            _CONTEXT, profile, source_id=updated.source_id, version_id=updated.effective_version_id
        )
        == 1
    )
    job = await repository.lease_embedding_job(
        _CONTEXT, profile, source_id=updated.source_id, version_id=updated.effective_version_id
    )
    assert job is not None
    page = await repository.embedding_job_chunks(_CONTEXT, job, limit=128)
    await repository.commit_embedding_batch(
        _CONTEXT, job, profile, records=_synthetic_dense_writes(page, vector), cursor=page[-1].chunk_id, complete=True
    )
    assert (await _measured_coverage(repository, profile, measurements, "repaired")).ready
    record_testsuite_property("fresh_dense2560_coverage_elapsed_ms", json.dumps(measurements, sort_keys=True))
