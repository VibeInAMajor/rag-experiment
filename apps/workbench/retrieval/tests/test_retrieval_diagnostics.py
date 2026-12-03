"""Returned-candidate diagnostics stay bounded, source-free and outside retrieval decisions."""

import json
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, datetime
from unittest.mock import create_autospec

import pytest

from apps.workbench.contracts.schemas import StageTiming
from apps.workbench.embedding.embedding import EmbeddingProfile
from apps.workbench.observability.tracing import StageOtlpExporter, TraceRecorder, trace_scope, trace_stage
from apps.workbench.persistence.models import (
    Chunk,
    LexicalHit,
    LexicalSearchSnapshot,
    PersistencePort,
    VectorHit,
    VectorSearchSnapshot,
    WorkspaceContext,
)
from apps.workbench.retrieval import diagnostics
from apps.workbench.retrieval.dense import DensePersistencePort, PostgresDenseRetriever, QueryEmbedding
from apps.workbench.retrieval.lexical import PostgresLexicalRetriever
from apps.workbench.retrieval.profile_registry import ProfileRollout
from apps.workbench.retrieval.profiles import dense_profile_definition

_CONTEXT = WorkspaceContext(workspace_id="private-workspace", trace_id="1" * 32)
_PROFILE = EmbeddingProfile(
    profile_id="diagnostic-model",
    profile_revision="diagnostic-model-r1",
    provider_adapter_id="tei-openai",
    model_id="offline-test-model",
    model_revision="a" * 40,
    model_digest="b" * 64,
    tokenizer_digest="c" * 64,
    tokenizer_revision="offline-tokenizer-r1",
    dimensions=32,
)


@pytest.fixture
def recorder() -> Iterator[TraceRecorder]:
    """Own a detached local recorder without network or default tracing changes."""
    instance = TraceRecorder()
    try:
        yield instance
    finally:
        instance.close(timeout=1)


def _chunk(index: int) -> Chunk:
    return Chunk(
        workspace_id=_CONTEXT.workspace_id,
        source_id="private-source-id",
        version_id="private-version-id",
        chunk_id=f"private-chunk-{index}",
        title="private-title-sentinel",
        content="private-source-content-sentinel",
        content_hash="d" * 64,
    )


def test_candidate_metadata_is_bounded_and_does_not_expose_evidence(recorder: TraceRecorder) -> None:
    """The maximum capture is fifty actual returned hits, with a finite cap reason on its parent."""
    hits = [LexicalHit(chunk=_chunk(index), rank=index, score=index / 100) for index in range(1, 52)]
    with trace_stage("lexical_retrieval", recorder=recorder, workspace_id=_CONTEXT.workspace_id) as span:
        span.set_counts(chunk_count=len(hits))
        diagnostics.observe_retrieval_candidates(span, hits, strategy="postgres_fts", top_k=50)
    assert recorder.flush(timeout=1)
    events = recorder.snapshot()
    (parent,) = [event for event in events if event.parent_span_id is None]
    children = [event for event in events if event.candidate_id_hash is not None]
    assert len(children) == 50 and parent.chunk_count == 51
    assert parent.retrieval_reason == "candidate_limit" and parent.requested_top_k == 50
    assert all(event.parent_span_id == parent.span_id and event.trace_id == parent.trace_id for event in children)
    assert [event.candidate_rank_original for event in children] == list(range(1, 51))
    assert all(event.candidate_rank_original == event.candidate_rank_returned for event in children)
    assert all(event.retrieval_filter == "workspace_active_version" for event in events)
    assert all(event.retrieval_strategy == "postgres_fts" for event in events)
    assert "private-" not in json.dumps([event.to_dict() for event in events])


@pytest.mark.parametrize("score", [float("nan"), float("inf"), -0.1, 2.1])
def test_invalid_candidate_scores_cannot_corrupt_the_operation(recorder: TraceRecorder, score: float) -> None:
    """Native distance bounds remain strict without changing successful retrieval or leaking invalid metadata."""
    with trace_stage("vector_retrieval", recorder=recorder, workspace_id=_CONTEXT.workspace_id) as span:
        span.set_retrieval(strategy="exact_dense", top_k=2, reason="returned_by_rank")
        span.set_retrieval_candidate(
            candidate_id="private-candidate", rank=1, score=score, score_type="cosine_distance"
        )
        result = "unchanged"
    assert result == "unchanged" and recorder.flush(timeout=1)
    (event,) = recorder.snapshot()
    assert event.candidate_id_hash is None and event.candidate_score is None
    assert event.retrieval_reason == "invalid_diagnostic_metadata"


def test_candidate_contract_rejects_invalid_ranks_and_keeps_workspace_hashes_separate(recorder: TraceRecorder) -> None:
    """A shared chunk identifier cannot correlate across workspaces; malformed rank fields fail closed."""
    for workspace in ("workspace-one", "workspace-two"):
        with trace_stage("lexical_retrieval", recorder=recorder, workspace_id=workspace) as span:
            span.set_retrieval(strategy="postgres_fts", top_k=1, reason="returned_by_rank")
            span.set_retrieval_candidate(
                candidate_id="same-private-id", rank=1, score=0.5, score_type="postgres_ts_rank_cd"
            )
    assert recorder.flush(timeout=1)
    first, second = recorder.snapshot()
    assert first.candidate_id_hash != second.candidate_id_hash
    for fields in ({"candidate_rank_original": 51}, {"candidate_rank_returned": 0}, {"candidate_id_hash": "private"}):
        with pytest.raises(ValueError):
            replace(first, **fields)


def test_diagnostic_failure_preserves_results_and_a_safe_reason(
    recorder: TraceRecorder, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An unavailable optional observer cannot turn persisted retrieval into an application failure."""

    def unavailable(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("private-observer-error")

    monkeypatch.setattr(diagnostics, "trace_stage", unavailable)
    with trace_stage("lexical_retrieval", recorder=recorder, workspace_id=_CONTEXT.workspace_id) as span:
        hits = [LexicalHit(chunk=_chunk(1), rank=1, score=0.2)]
        diagnostics.observe_retrieval_candidates(span, hits, strategy="postgres_fts", top_k=1)
        assert len(hits) == 1 and hits[0].chunk.content == "private-source-content-sentinel"
    assert recorder.flush(timeout=1)
    (event,) = recorder.snapshot()
    assert event.status == "ok" and event.retrieval_reason == "diagnostic_unavailable"
    assert "private-" not in json.dumps(event.to_dict())


@pytest.mark.asyncio
@pytest.mark.parametrize("strategy", ["postgres_fts", "exact_dense"])
async def test_real_retrieval_components_emit_native_rank_and_score_metadata(
    recorder: TraceRecorder, strategy: str
) -> None:
    """Observe actual lexical/vector component boundaries with offline ports, leaving returned snapshots identical."""
    with trace_scope(recorder=recorder):
        if strategy == "postgres_fts":
            lexical_snapshot = LexicalSearchSnapshot(
                corpus_revision="revision",
                index_generation_id=7,
                hits=[LexicalHit(chunk=_chunk(1), rank=1, score=0.3)],
                chunk_count=1,
                content_bytes=30,
                corpus_load_duration_ms=0.0,
                retrieval_duration_ms=0.0,
            )
            repository = create_autospec(PersistencePort, instance=True)
            repository.lexical_search_snapshot.return_value = lexical_snapshot
            lexical_output = await PostgresLexicalRetriever(repository).run_async(
                _CONTEXT, "private-query-sentinel", top_k=1
            )
            assert lexical_output["snapshot"] is lexical_snapshot
        else:
            definition = dense_profile_definition(_PROFILE, capacity_policy_id="offline-capacity")
            rollout = ProfileRollout(
                workspace_id=_CONTEXT.workspace_id,
                profile_id=definition.profile_id,
                profile_revision=definition.profile_revision,
                state="active",
                policy_hash=definition.policy_hash,
                rollout_version=1,
                qualified_generation_id=7,
            )
            dense_snapshot = VectorSearchSnapshot(
                corpus_revision="revision",
                index_generation_id=7,
                embedding_profile_revision=_PROFILE.profile_revision,
                embedding_profile_fingerprint=_PROFILE.fingerprint,
                hits=[VectorHit(chunk=_chunk(1), rank=1, distance=0.25)],
                chunk_count=1,
                content_bytes=30,
                corpus_load_duration_ms=0.0,
                retrieval_duration_ms=0.0,
            )
            now = datetime.now(UTC).isoformat()
            query = QueryEmbedding(
                corpus_revision="revision",
                index_generation_id=7,
                documents=[],
                chunk_count=1,
                content_bytes=30,
                vector=(1.0,) + (0.0,) * 31,
                timing=StageTiming(stage="query_embedding", duration_ms=0.0, started_at=now, finished_at=now),
            )
            repository = create_autospec(DensePersistencePort, instance=True)
            repository.vector_search_snapshot.return_value = dense_snapshot
            dense_output = await PostgresDenseRetriever(
                repository, profile=_PROFILE, definition=definition, rollout=rollout
            ).run_async(_CONTEXT, query, top_k=1)
            assert dense_output["snapshot"].hits == dense_snapshot.hits
    assert recorder.flush(timeout=1)
    events = recorder.snapshot()
    (candidate,) = [event for event in events if event.candidate_id_hash is not None]
    assert candidate.retrieval_strategy == strategy
    assert candidate.candidate_score == (0.3 if strategy == "postgres_fts" else 0.25)
    assert candidate.candidate_rank_original == candidate.candidate_rank_returned == 1
    assert candidate.candidate_score_type == (
        "postgres_ts_rank_cd" if strategy == "postgres_fts" else "cosine_distance"
    )
    assert candidate.index_generation_hash is not None
    assert "private-" not in json.dumps([event.to_dict() for event in events])

    class Sink:
        def __init__(self) -> None:
            self.spans: list[dict[str, object]] = []

        def send(self, spans: list[dict[str, object]]) -> None:
            self.spans.extend(spans)

    sink = Sink()
    StageOtlpExporter(sink=sink).export(events)
    assert len(sink.spans) == len(events) and "private-" not in json.dumps(sink.spans)
    assert "candidate_rank_original" in json.dumps(sink.spans)
