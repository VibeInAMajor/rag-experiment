"""Worker tests exercise actual input preparation, safe cache keys and source/lease fencing."""

import hashlib
import json
from pathlib import Path
from typing import Any
from unittest.mock import create_autospec

import pytest

from apps.workbench.configuration.document_processing import DocumentProcessingSettings
from apps.workbench.embedding.embedding import (
    EmbeddingBatch,
    EmbeddingError,
    EmbeddingErrorCode,
    EmbeddingProfile,
    EmbeddingRequest,
    prepare_embedding_request,
    validate_embedding_batch,
)
from apps.workbench.embedding.embedding_ingestion import EmbeddingIngestionService, embedding_candidate_input
from apps.workbench.embedding.embedding_jobs import (
    EmbeddingCandidate,
    EmbeddingJob,
    EmbeddingOwnershipLost,
    EmbeddingPersistencePort,
    EmbeddingWorkStatistics,
)
from apps.workbench.observability.tracing import TraceRecorder, trace_scope
from apps.workbench.persistence.models import WorkspaceContext


class _Counter:
    counter_revision = "worker-test-counter-r1"

    def count_tokens(self, text: str) -> int:
        return len(text.split()) + 1


class _Provider:
    def __init__(self, profile: EmbeddingProfile) -> None:
        self.profile = profile
        self.requests: list[EmbeddingRequest] = []
        self.error: EmbeddingErrorCode | None = None
        self.change_identity = False

    async def warm_up_async(self) -> None:
        return None

    async def close_async(self) -> None:
        return None

    async def embed(self, request: EmbeddingRequest) -> EmbeddingBatch:
        self.requests.append(request)
        if self.error is not None:
            raise EmbeddingError(self.error)
        prepared = prepare_embedding_request(self.profile, request, _Counter())
        batch = validate_embedding_batch(
            self.profile,
            request,
            prepared,
            vectors=tuple((1.0,) + (0.0,) * 31 for _ in request.items),
            usage_tokens=sum(item.token_count for item in prepared),
            usage_provenance="provider_reported",
            duration_ms=1.0,
        )
        return batch.model_copy(update={"model_digest": "0" * 64}) if self.change_identity else batch


def _profile(**changes: Any) -> EmbeddingProfile:
    return EmbeddingProfile(
        **{
            "profile_id": "worker-test",
            "profile_revision": "worker-test-r1",
            "provider_adapter_id": "tei-openai",
            "model_id": "fake-unit-test",
            "model_revision": "a" * 40,
            "model_digest": "b" * 64,
            "tokenizer_digest": "c" * 64,
            "tokenizer_revision": _Counter.counter_revision,
            "dimensions": 32,
            **changes,
        }
    )


def _candidate(chunk_id: str, text: str = "same reusable text") -> EmbeddingCandidate:
    return EmbeddingCandidate(
        workspace_id="development",
        source_id="source",
        version_id="version",
        chunk_id=chunk_id,
        content=text,
        content_hash=hashlib.sha256(text.encode()).hexdigest(),
        metadata={"heading_path": ["Section"]},
        version_metadata={"parser_revision": "parser-r1", "processing_profile_fingerprint": "processing-r1"},
    )


def _job(profile: EmbeddingProfile | None = None) -> EmbeddingJob:
    profile = _profile() if profile is None else profile
    return EmbeddingJob(
        workspace_id="development",
        job_id="job",
        source_id="source",
        version_id="version",
        profile_id=profile.profile_id,
        profile_revision=profile.profile_revision,
        profile_fingerprint=profile.fingerprint,
        status="running",
        attempts=1,
        owner_token="lease-owner",
    )


def _store(profile: EmbeddingProfile | None = None) -> Any:
    store = create_autospec(EmbeddingPersistencePort, instance=True)
    store.lease_embedding_job.return_value = _job(profile)
    store.lookup_embedding_cache.return_value = {}

    def commit(
        _context: WorkspaceContext, job: EmbeddingJob, _profile: EmbeddingProfile, **fields: Any
    ) -> EmbeddingJob:
        return job.model_copy(
            update={"cursor": fields["cursor"], "status": "completed" if fields.get("complete") else "running"}
        )

    store.commit_embedding_batch.side_effect = commit
    return store


def _worker(store: Any, provider: _Provider, *, profile: EmbeddingProfile | None = None) -> EmbeddingIngestionService:
    return EmbeddingIngestionService(store, provider, profile=profile or provider.profile, counter=_Counter())


def test_input_reuse_ignores_occurrence_but_binds_processing_and_model_policy() -> None:
    """Compatible content may cross source versions only within an identical input/processing namespace."""
    candidate, profile = _candidate("first"), _profile()
    original = embedding_candidate_input(candidate, profile)
    assert (
        embedding_candidate_input(candidate.model_copy(update={"version_id": "next", "chunk_id": "other"}), profile)
        == original
    )
    assert (
        embedding_candidate_input(
            candidate.model_copy(
                update={"version_metadata": {**candidate.version_metadata, "parser_revision": "parser-r2"}}
            ),
            profile,
        )[1]
        != original[1]
    )
    assert embedding_candidate_input(candidate, profile.model_copy(update={"model_digest": "d" * 64}))[1] != original[1]


def test_stored_heading_prefix_policy_is_reconstructed_and_mismatch_refused(tmp_path: Path) -> None:
    """Actual admission prefixes must match the historical hashes before any model call."""
    processing = DocumentProcessingSettings.model_validate(
        {
            "native_model_guard": {
                "enabled": True,
                "prefix": "passage: ",
                "include_heading_path": True,
                "local_asset_directory": str(tmp_path),
            }
        }
    )
    candidate = _candidate("item").model_copy(
        update={
            "version_metadata": {
                "document_processing": {"native_model_guard": processing.safe_manifest()["native_model_guard"]}
            }
        }
    )
    text, _ = embedding_candidate_input(candidate, _profile(), processing=processing)
    assert text == "passage: Section\n\nsame reusable text"
    with pytest.raises(EmbeddingError, match=EmbeddingErrorCode.INVALID_REQUEST):
        embedding_candidate_input(candidate, _profile())


def test_valid_long_heading_retains_the_existing_chunking_contract() -> None:
    """Accepted Markdown headings must not poison a job, including headings omitted from model input."""
    candidate = _candidate("long-heading").model_copy(update={"metadata": {"heading_path": ["Д" * 3000]}})
    text, _ = embedding_candidate_input(candidate, _profile())
    assert text == candidate.content


@pytest.mark.parametrize("heading", ["Д" * 4096, "\ud800"])
def test_heading_metadata_remains_bounded_by_canonical_utf8_bytes(heading: str) -> None:
    """The existing 8192-byte total bound and valid Unicode still apply before any inference."""
    candidate = _candidate("invalid-heading").model_copy(update={"metadata": {"heading_path": [heading]}})
    with pytest.raises(EmbeddingError, match=EmbeddingErrorCode.INVALID_REQUEST):
        embedding_candidate_input(candidate, _profile())


@pytest.mark.asyncio
async def test_duplicate_occurrences_generate_one_input_and_commit_all_source_mappings() -> None:
    """Deduplication saves inference while retaining separate version/chunk references."""
    store, provider = _store(), _Provider(_profile())
    store.embedding_job_chunks.side_effect = [(_candidate("a"), _candidate("b")), ()]
    worker = _worker(store, provider)
    context = WorkspaceContext(workspace_id="development")
    assert await worker.process_one(context)
    records = store.commit_embedding_batch.call_args.kwargs["records"]
    assert [item.chunk_id for item in records] == ["a", "b"]
    assert len(provider.requests) == 1 and len(provider.requests[0].items) == 1
    assert records[0].input_hash == records[1].input_hash
    assert await worker.process_one(context)
    assert store.commit_embedding_batch.call_args.kwargs["complete"] is True
    assert worker.statistics()["processed_chunks"] == 2
    assert worker.statistics()["generated_inputs"] == 1


@pytest.mark.asyncio
async def test_compatible_cache_avoids_provider_dispatch() -> None:
    """Cached ready vectors attach to the new occurrence without opening another inference path."""
    store, provider = _store(), _Provider(_profile())
    candidate = _candidate("cached")
    text, processing_digest = embedding_candidate_input(candidate, provider.profile)
    store.lookup_embedding_cache.return_value = {
        (processing_digest, hashlib.sha256(text.encode()).hexdigest()): (1.0,) + (0.0,) * 31
    }
    store.embedding_job_chunks.return_value = (candidate,)
    worker = _worker(store, provider)
    assert await worker.process_one(WorkspaceContext(workspace_id="development"))
    assert not provider.requests
    assert worker.statistics()["reused_chunks"] == 1


@pytest.mark.asyncio
async def test_batch_token_bound_commits_only_a_contiguous_prefix() -> None:
    """A smaller profile batch cap must not skip unprocessed chunk IDs in the durable cursor."""
    profile = _profile(max_tokens=4, max_batch_tokens=4)
    store, provider = _store(profile), _Provider(profile)
    store.embedding_job_chunks.return_value = (_candidate("a", "first text"), _candidate("b", "second text"))
    assert await _worker(store, provider).process_one(WorkspaceContext(workspace_id="development"))
    fields = store.commit_embedding_batch.call_args.kwargs
    assert fields["cursor"] == "a" and len(fields["records"]) == 1
    assert len(provider.requests[0].items) == 1


@pytest.mark.asyncio
async def test_smaller_page_preserves_profile_identity_and_limits_database_read() -> None:
    """Quota smoothing may reduce a packet without creating an uncalibrated model profile."""
    profile = _profile(max_batch_items=8)
    store, provider = _store(), _Provider(profile)
    store.embedding_job_chunks.return_value = (_candidate("a"),)
    context = WorkspaceContext(workspace_id="development")
    assert await _worker(store, provider).process_one(context, max_items=4)
    assert store.embedding_job_chunks.call_args.kwargs["limit"] == 4
    assert provider.requests[0].profile_revision == profile.profile_revision


@pytest.mark.asyncio
@pytest.mark.parametrize("page_size", [0, 9, True])
async def test_page_limit_cannot_expand_calibrated_batch_or_start_work(page_size: int) -> None:
    """Invalid operator pacing bounds fail before leasing or provider dispatch."""
    store, provider = _store(), _Provider(_profile(max_batch_items=8))
    with pytest.raises(ValueError, match="page size"):
        await _worker(store, provider).process_one(WorkspaceContext(workspace_id="development"), max_items=page_size)
    store.lease_embedding_job.assert_not_called()
    assert not provider.requests


@pytest.mark.asyncio
@pytest.mark.parametrize("code", [EmbeddingErrorCode.RATE_LIMITED, EmbeddingErrorCode.MODEL_UNAVAILABLE])
async def test_retryable_provider_failure_preserves_queue_without_writing_vectors(code: EmbeddingErrorCode) -> None:
    """A transport failure records bounded retry state and never advances the cursor."""
    store, provider = _store(), _Provider(_profile())
    provider.error = code
    store.embedding_job_chunks.return_value = (_candidate("a"),)
    assert await _worker(store, provider).process_one(WorkspaceContext(workspace_id="development"))
    store.commit_embedding_batch.assert_not_called()
    assert store.fail_embedding_job.call_args.kwargs["retryable"] is True
    assert store.fail_embedding_job.call_args.kwargs["error_code"] == code.value


@pytest.mark.asyncio
async def test_expired_capacity_pauses_worker_without_poisoning_the_corpus() -> None:
    """Recalibration is an operator concern rather than a permanent document failure."""
    store, provider = _store(), _Provider(_profile())
    provider.error = EmbeddingErrorCode.NOT_QUALIFIED
    store.embedding_job_chunks.return_value = (_candidate("a"),)
    with pytest.raises(EmbeddingError, match=EmbeddingErrorCode.NOT_QUALIFIED):
        await _worker(store, provider).process_one(WorkspaceContext(workspace_id="development"))
    store.commit_embedding_batch.assert_not_called()
    assert store.fail_embedding_job.call_args.kwargs["retryable"] is True
    assert store.fail_embedding_job.call_args.kwargs["retry_after_seconds"] == 60


@pytest.mark.asyncio
async def test_wrong_model_response_is_poisoned_before_persistence() -> None:
    """A typed but forged provider result cannot certify another model's vector."""
    store, provider = _store(), _Provider(_profile())
    provider.change_identity = True
    store.embedding_job_chunks.return_value = (_candidate("a"),)
    assert await _worker(store, provider).process_one(WorkspaceContext(workspace_id="development"))
    store.commit_embedding_batch.assert_not_called()
    assert store.fail_embedding_job.call_args.kwargs["retryable"] is False


@pytest.mark.asyncio
async def test_source_replacement_abandons_late_result_and_leases_fresh_work() -> None:
    """A stale lease is a normal fence outcome and cannot attach paid output to a new source version."""
    store, provider = _store(), _Provider(_profile())
    store.embedding_job_chunks.return_value = (_candidate("a"),)
    store.commit_embedding_batch.side_effect = EmbeddingOwnershipLost()
    worker = _worker(store, provider)
    context = WorkspaceContext(workspace_id="development")
    assert await worker.process_one(context)
    store.lease_embedding_job.return_value = None
    assert not await worker.process_one(context)
    assert worker.statistics()["processed_chunks"] == 0


@pytest.mark.asyncio
async def test_job_trace_survives_worker_restart_without_grouping_unrelated_jobs() -> None:
    """Job-scoped SQL and provider correlation survives restart without changing caller authorization."""
    recorder = TraceRecorder()
    context = WorkspaceContext(workspace_id="development", trace_id="operator-request")
    requests: list[EmbeddingRequest] = []
    try:
        with trace_scope(recorder=recorder, trace_id="c" * 32):
            for job_id in ("private-job-first", "private-job-first", "private-job-second"):
                store, provider = _store(), _Provider(_profile())
                store.lease_embedding_job.return_value = _job().model_copy(update={"job_id": job_id})
                store.embedding_job_chunks.return_value = (_candidate("a"),)
                assert await _worker(store, provider).process_one(context)
                requests.extend(provider.requests)
                committed_context = store.commit_embedding_batch.call_args.args[0]
                assert committed_context.trace_id == provider.requests[0].trace_id
                assert committed_context.workspace_id == context.workspace_id
        assert recorder.flush()
        events = recorder.snapshot()
        jobs = [event for event in events if event.stage == "queue_job"]
        assert len(jobs) == 3
        assert requests[0].trace_id == requests[1].trace_id != requests[2].trace_id
        assert [event.trace_id for event in jobs] == [request.trace_id for request in requests]
        assert all(event.trace_id != "c" * 32 for event in jobs)
        for event in events:
            if event.stage == "vector_upsert":
                assert any(job.trace_id == event.trace_id and job.span_id == event.parent_span_id for job in jobs)
        assert context.trace_id == "operator-request"
        assert "private-job" not in json.dumps([event.to_dict() for event in events])
    finally:
        recorder.close()


@pytest.mark.asyncio
async def test_reuse_metrics_separate_cached_occurrences_from_within_batch_duplicates() -> None:
    """An exact-token counterfactual never reports duplicate deduplication as a durable cache hit."""
    store, provider = _store(), _Provider(_profile())
    cached = _candidate("cached")
    text, processing_digest = embedding_candidate_input(cached, provider.profile)
    store.lookup_embedding_cache.return_value = {
        (processing_digest, hashlib.sha256(text.encode()).hexdigest()): (1.0,) + (0.0,) * 31
    }
    store.embedding_job_chunks.return_value = (
        cached,
        _candidate("cached-duplicate"),
        _candidate("new", "new changed input"),
        _candidate("new-duplicate", "new changed input"),
    )
    worker = _worker(store, provider)
    await worker.process_one(WorkspaceContext(workspace_id="development"))
    stats = EmbeddingWorkStatistics.model_validate(worker.statistics())
    assert stats.processed_chunks == 4
    assert stats.reused_chunks == 2 and stats.duplicate_input_chunks == 1
    assert stats.baseline_input_tokens == 16
    assert stats.reused_input_tokens == 8 and stats.duplicate_input_tokens == 4
    assert stats.avoided_input_tokens == 12
    assert stats.provider_invocations == stats.validated_provider_requests == stats.generated_inputs == 1
    assert stats.generated_input_tokens == stats.requested_input_tokens == stats.provider_reported_tokens == 4
    assert stats.tokenizer_counted_proxy_tokens == stats.unknown_usage_requests == 0
    assert stats.provider_duration_ms == 1.0


@pytest.mark.asyncio
async def test_cache_only_page_has_saved_tokens_and_zero_provider_inference_evidence() -> None:
    """One cached vector avoids dispatch without inventing a duration or a provider usage receipt."""
    store, provider = _store(), _Provider(_profile())
    candidate = _candidate("cached")
    text, processing_digest = embedding_candidate_input(candidate, provider.profile)
    store.lookup_embedding_cache.return_value = {
        (processing_digest, hashlib.sha256(text.encode()).hexdigest()): (1.0,) + (0.0,) * 31
    }
    store.embedding_job_chunks.return_value = (candidate,)
    worker = _worker(store, provider)
    await worker.process_one(WorkspaceContext(workspace_id="development"))
    stats = worker.statistics()
    assert stats["baseline_input_tokens"] == stats["reused_input_tokens"] == stats["avoided_input_tokens"] == 4
    assert stats["provider_invocations"] == stats["generated_input_tokens"] == stats["provider_reported_tokens"] == 0
    assert stats["provider_duration_ms"] == 0.0


@pytest.mark.asyncio
async def test_failed_or_stale_work_does_not_claim_committed_reuse_savings() -> None:
    """Provider work survives accounting even when its result cannot advance the fenced source cursor."""
    for stale in (False, True):
        store, provider = _store(), _Provider(_profile())
        store.embedding_job_chunks.return_value = (_candidate("first"), _candidate("duplicate"))
        if stale:
            store.commit_embedding_batch.side_effect = EmbeddingOwnershipLost()
        else:
            provider.error = EmbeddingErrorCode.MODEL_UNAVAILABLE
        worker = _worker(store, provider)
        await worker.process_one(WorkspaceContext(workspace_id="development"))
        stats = worker.statistics()
        assert stats["provider_invocations"] == 1 and stats["requested_input_tokens"] == 4
        assert stats["failed_provider_requests"] == (0 if stale else 1)
        assert stats["unknown_usage_requests"] == (0 if stale else 1)
        assert stats["generated_input_tokens"] == (4 if stale else 0)
        assert stats["processed_chunks"] == stats["reused_chunks"] == stats["duplicate_input_chunks"] == 0
        assert stats["baseline_input_tokens"] == stats["avoided_input_tokens"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize("provenance", ["tokenizer_counted_proxy", "unknown"])
async def test_usage_accounting_never_promotes_a_tokenizer_proxy_to_provider_reported(
    provenance: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The worker preserves the producer's usage provenance instead of charging guessed provider tokens."""
    store, provider = _store(), _Provider(_profile())
    store.embedding_job_chunks.return_value = (_candidate("first"),)
    embed = provider.embed

    async def response(request: EmbeddingRequest) -> EmbeddingBatch:
        output = await embed(request)
        return output.model_copy(
            update={
                "usage_provenance": provenance,
                "usage_tokens": 4 if provenance == "tokenizer_counted_proxy" else None,
            }
        )

    monkeypatch.setattr(provider, "embed", response)
    worker = _worker(store, provider)
    await worker.process_one(WorkspaceContext(workspace_id="development"))
    stats = worker.statistics()
    assert stats["provider_reported_tokens"] == 0
    assert stats["tokenizer_counted_proxy_tokens"] == (4 if provenance == "tokenizer_counted_proxy" else 0)
    assert stats["unknown_usage_requests"] == (1 if provenance == "unknown" else 0)


@pytest.mark.asyncio
async def test_source_scoped_worker_claims_only_the_requested_version() -> None:
    """A bounded operator run cannot silently drain unrelated pending corpus work."""
    store, provider = _store(), _Provider(_profile())
    store.embedding_job_chunks.return_value = (_candidate("first"),)
    worker = _worker(store, provider)
    await worker.process_one(WorkspaceContext(workspace_id="development"), source_id="source", version_id="version")
    assert store.lease_embedding_job.call_args.kwargs == {
        "lease_seconds": 120,
        "source_id": "source",
        "version_id": "version",
    }
    with pytest.raises(EmbeddingError, match=EmbeddingErrorCode.IDENTITY_MISMATCH):
        await worker.process_one(WorkspaceContext(workspace_id="development"), source_id="other", version_id="version")
    assert len(provider.requests) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("source_id,version_id", [("source", None), (None, "version"), ("../source", "version")])
async def test_source_scope_is_complete_and_validated_before_leasing(
    source_id: str | None, version_id: str | None
) -> None:
    """Invalid partial scopes cannot become an unfiltered corpus job claim."""
    store, provider = _store(), _Provider(_profile())
    with pytest.raises(ValueError):
        await _worker(store, provider).process_one(
            WorkspaceContext(workspace_id="development"), source_id=source_id, version_id=version_id
        )
    store.lease_embedding_job.assert_not_called()
    assert not provider.requests


@pytest.mark.asyncio
@pytest.mark.parametrize("field,value", [("workspace_id", "foreign"), ("profile_fingerprint", "0" * 64)])
async def test_foreign_or_incompatible_lease_is_refused_before_provider_dispatch(field: str, value: str) -> None:
    """A misbehaving persistence producer cannot spend inference under a different scope or model."""
    store, provider = _store(), _Provider(_profile())
    store.lease_embedding_job.return_value = _job().model_copy(update={field: value})
    with pytest.raises(EmbeddingError, match=EmbeddingErrorCode.IDENTITY_MISMATCH):
        await _worker(store, provider).process_one(WorkspaceContext(workspace_id="development"))
    store.embedding_job_chunks.assert_not_called()
    assert not provider.requests


@pytest.mark.asyncio
async def test_mismatched_source_occurrence_is_refused_before_provider_dispatch() -> None:
    """New source mappings cannot be populated using an unrelated version's returned candidate."""
    store, provider = _store(), _Provider(_profile())
    store.embedding_job_chunks.return_value = (_candidate("wrong").model_copy(update={"version_id": "other"}),)
    with pytest.raises(EmbeddingError, match=EmbeddingErrorCode.IDENTITY_MISMATCH):
        await _worker(store, provider).process_one(WorkspaceContext(workspace_id="development"))
    store.commit_embedding_batch.assert_not_called()
    assert not provider.requests


@pytest.mark.asyncio
async def test_disabled_reuse_recomputes_cached_inputs_without_reading_or_deleting_history() -> None:
    """Operator rollback skips physical-cache reads while keeping bounded batch deduplication and publication."""
    store, provider = _store(), _Provider(_profile())
    candidate = _candidate("first")
    text, processing_digest = embedding_candidate_input(candidate, provider.profile)
    store.lookup_embedding_cache.return_value = {
        (processing_digest, hashlib.sha256(text.encode()).hexdigest()): (1.0,) + (0.0,) * 31
    }
    store.embedding_job_chunks.return_value = (candidate, _candidate("duplicate"))
    worker = EmbeddingIngestionService(
        store, provider, profile=provider.profile, counter=_Counter(), reuse_cached_vectors=False
    )
    await worker.process_one(WorkspaceContext(workspace_id="development"))
    store.lookup_embedding_cache.assert_not_called()
    assert len(provider.requests) == len(provider.requests[0].items) == 1
    assert len(store.commit_embedding_batch.call_args.kwargs["records"]) == 2
    stats = worker.statistics()
    assert stats["reused_chunks"] == stats["reused_input_tokens"] == 0
    assert stats["duplicate_input_chunks"] == stats["generated_inputs"] == 1
    assert stats["requested_input_tokens"] == stats["generated_input_tokens"] == 4
