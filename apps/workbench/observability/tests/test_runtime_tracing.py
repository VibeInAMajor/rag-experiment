"""Bounded runtime tracing remains safe and independent of collector availability."""

import asyncio
import json
from collections.abc import Iterator
from hashlib import sha256
from threading import Event
from time import monotonic
from typing import Any

import pytest

from apps.workbench.contracts.schemas import AgentCall, AgentUsage
from apps.workbench.observability import tracing
from apps.workbench.observability.tracing import (
    StageEvent,
    StageOtlpExporter,
    TraceRecorder,
    current_trace_context,
    trace_scope,
    trace_stage,
)


@pytest.fixture
def recorder() -> Iterator[TraceRecorder]:
    """Release the isolated recorder after each test without modifying global defaults."""
    instance = TraceRecorder()
    try:
        yield instance
    finally:
        instance.close(timeout=1)


def test_private_context_and_exception_details_cannot_enter_stage_metadata(recorder: TraceRecorder) -> None:
    """Arbitrary labels are hashes and unexpected exception codes remain a finite generic category."""
    private = "private-source-query-credential-marker"

    class PrivateFailure(ValueError):
        code = private

    failure = PrivateFailure(private)
    with (
        pytest.raises(PrivateFailure) as propagated,
        trace_scope(
            recorder=recorder,
            trace_id=private,
            workspace_id=private,
            run_id=private,
            job_id=private,
            profile_id=private,
            profile_revision=private,
            index_generation=private,
            model_revision=private,
        ),
        trace_stage("sql") as span,
    ):
        span.set_counts(chunk_count=7, token_count=19, reserved_tokens=25, token_provenance="tokenizer_counted_proxy")
        raise failure
    assert propagated.value is failure
    assert recorder.flush(timeout=1)
    events = recorder.snapshot()
    assert len(events) == 1
    event = events[0]
    assert event.status == "error" and event.error_code == "INTERNAL_ERROR"
    assert event.chunk_count == 7 and event.token_count == 19 and event.reserved_tokens == 25
    assert event.token_provenance == "tokenizer_counted_proxy"
    assert private not in json.dumps(event.to_dict())
    assert len(event.trace_id) == 32
    assert all(
        value is not None and len(value) == 64
        for value in (
            event.workspace_hash,
            event.run_id,
            event.job_id,
            event.profile_id_hash,
            event.profile_revision_hash,
            event.index_generation_hash,
            event.model_revision_hash,
        )
    )
    assert current_trace_context() is None


@pytest.mark.asyncio
async def test_async_tasks_and_thread_handoffs_preserve_parents_without_context_leak(recorder: TraceRecorder) -> None:
    """Independent concurrent requests inherit only their own workspace, trace and parent identities."""

    def sql_operation() -> None:
        with trace_stage("sql"):
            assert current_trace_context() is not None

    async def request(identifier: int) -> str:
        trace_id = f"{identifier:032x}"
        with (
            trace_scope(recorder=recorder, trace_id=trace_id, workspace_id=f"workspace-{identifier}"),
            trace_stage("http_request"),
        ):
            await asyncio.sleep(0)
            await asyncio.to_thread(sql_operation)
            with trace_stage("search"):
                await asyncio.sleep(0)
        assert current_trace_context() is None
        return trace_id

    trace_ids = await asyncio.gather(request(1), request(2))
    assert recorder.flush(timeout=1)
    events = recorder.snapshot()
    assert len(events) == 6
    for trace_id in trace_ids:
        group = [event for event in events if event.trace_id == trace_id]
        root = next(event for event in group if event.stage == "http_request")
        assert root.parent_span_id is None
        assert {event.parent_span_id for event in group if event is not root} == {root.span_id}
        assert len({event.workspace_hash for event in group}) == 1
    assert len({event.workspace_hash for event in events}) == 2


@pytest.mark.parametrize(
    ("failure", "status", "code"),
    [
        (asyncio.CancelledError("private-cancel"), "cancelled", "CANCELLED"),
        (TimeoutError("private-timeout"), "error", "TIMEOUT"),
    ],
)
def test_cancellation_and_timeout_are_recorded_without_replacing_the_error(
    recorder: TraceRecorder, failure: BaseException, status: str, code: str
) -> None:
    """Telemetry preserves cancellation semantics and keeps exception messages out of exported events."""
    with pytest.raises(type(failure)) as propagated, trace_stage("query_embedding", recorder=recorder):
        raise failure
    assert propagated.value is failure
    assert recorder.flush(timeout=1)
    event = recorder.snapshot()[0]
    assert event.status == status and event.error_code == code
    assert "private" not in json.dumps(event.to_dict())
    assert current_trace_context() is None


def test_sampling_and_count_retention_have_explicit_coverage_counters() -> None:
    """Sampled-out observations and evicted local records remain distinguishable from exported spans."""
    sampled = TraceRecorder(sample_rate=0)
    retained = TraceRecorder(retention=2)
    try:
        for _ in range(5):
            with trace_stage("sql", recorder=sampled):
                pass
            with trace_stage("sql", recorder=retained):
                pass
        assert sampled.flush(timeout=1) and retained.flush(timeout=1)
        assert sampled.snapshot() == ()
        assert sampled.counters().sampled_out == 5 and sampled.counters().enqueued == 0
        assert len(retained.snapshot()) == retained.counters().retained == 2
        assert retained.counters().enqueued == 5 and retained.counters().dropped == 0
        assert retained.counters().exported == 0
    finally:
        sampled.close(timeout=1)
        retained.close(timeout=1)


def test_local_retention_expires_without_an_exporter(monkeypatch: pytest.MonkeyPatch) -> None:
    """The local window obeys its time limit even when no further event arrives."""
    recorder = TraceRecorder(retention_seconds=1)
    try:
        with trace_stage("sql", recorder=recorder):
            pass
        assert recorder.flush(timeout=1)
        assert len(recorder.snapshot()) == 1
        expired_time = monotonic() + 2
        monkeypatch.setattr(tracing, "monotonic", lambda: expired_time)
        assert recorder.snapshot() == () and recorder.counters().retained == 0
    finally:
        recorder.close(timeout=1)


def test_invalid_optional_counts_are_omitted_without_changing_the_operation(recorder: TraceRecorder) -> None:
    """Rejected optional metadata cannot corrupt the result of the instrumented operation."""
    with trace_stage("source_publish", recorder=recorder) as span:
        span.set_counts(chunk_count=-1, token_count=2**53)
        result = "published"
    assert result == "published" and recorder.flush(timeout=1)
    event = recorder.snapshot()[0]
    assert event.chunk_count is None and event.token_count is None
    assert event.status == "ok"


def test_additive_retrieval_metadata_preserves_the_previous_positional_event_contract(recorder: TraceRecorder) -> None:
    """The old final schema-version argument must not become a retrieval-strategy value."""
    with trace_stage("sql", recorder=recorder, workspace_id="legacy-workspace") as span:
        span.set_counts(chunk_count=2, token_count=3)
    assert recorder.flush(timeout=1)
    (event,) = recorder.snapshot()
    legacy = StageEvent(
        event.trace_id,
        event.span_id,
        event.parent_span_id,
        event.stage,
        event.status,
        event.started_at,
        event.finished_at,
        event.duration_ms,
        event.workspace_hash,
        event.run_id,
        event.job_id,
        event.profile_id_hash,
        event.profile_revision_hash,
        event.index_generation_hash,
        event.model_revision_hash,
        event.error_code,
        event.chunk_count,
        event.token_count,
        event.reserved_tokens,
        event.token_provenance,
        1,
    )
    assert legacy == event and legacy.schema_version == 1
    assert legacy.retrieval_strategy is None and legacy.candidate_id_hash is None


def test_unavailable_exporter_keeps_local_events_and_safe_failure_counts() -> None:
    """An exporter exception is isolated in the background consumer without erasing local evidence."""

    class FailedExporter:
        def export(self, events: tuple[StageEvent, ...]) -> None:
            assert events
            raise RuntimeError("private-export-error")

    recorder = TraceRecorder(exporter=FailedExporter())
    try:
        with trace_stage("source_publish", recorder=recorder):
            outcome = "published"
        assert outcome == "published" and recorder.flush(timeout=1)
        assert len(recorder.snapshot()) == recorder.counters().export_failures == 1
        assert recorder.counters().exported == 0
    finally:
        recorder.close(timeout=1)


def test_slow_exporter_cannot_block_producers_or_exceed_queue_capacity() -> None:
    """A blocked subscriber drops bounded optional telemetry while operations keep completing."""
    entered, release = Event(), Event()

    class SlowExporter:
        def export(self, _events: tuple[StageEvent, ...]) -> None:
            entered.set()
            assert release.wait(timeout=2)

    recorder = TraceRecorder(queue_size=1, retention=2, exporter=SlowExporter())
    try:
        with trace_stage("sql", recorder=recorder):
            pass
        assert entered.wait(timeout=1)
        started = monotonic()
        for _ in range(50):
            with trace_stage("sql", recorder=recorder):
                pass
        elapsed = monotonic() - started
        counters = recorder.counters()
        assert elapsed < 0.5
        assert counters.queue_depth <= 1 and counters.retained <= 2
        assert counters.dropped >= 49
        assert not recorder.flush(timeout=0)
        recorder.close(timeout=0)
        with trace_stage("sql", recorder=recorder):
            pass
        assert recorder.counters().dropped >= 50
    finally:
        release.set()
        recorder.close(timeout=1)


def test_otlp_projection_preserves_safe_ids_parentage_and_actual_stage_times(recorder: TraceRecorder) -> None:
    """Runtime spans use the real API correlation trace and contain only safe completed-stage metadata."""
    trace_id = "a" * 32
    with (
        trace_scope(recorder=recorder, trace_id=trace_id, workspace_id="private-workspace"),
        trace_stage("search") as parent,
    ):
        parent.set_identity(profile_id="private-profile", profile_revision="private-revision", index_generation=3)
        with trace_stage("lexical_retrieval") as child:
            child.set_counts(chunk_count=2)
    assert recorder.flush(timeout=1)
    captured: list[list[dict[str, object]]] = []

    class Sink:
        def send(self, spans: list[dict[str, object]]) -> None:
            captured.append(spans)

    StageOtlpExporter(sink=Sink()).export(recorder.snapshot())
    assert len(captured) == 1 and len(captured[0]) == 2
    spans: list[dict[str, Any]] = captured[0]
    root = next(span for span in spans if span["name"] == "search")
    nested = next(span for span in spans if span["name"] == "lexical_retrieval")
    assert root["traceId"] == nested["traceId"] == trace_id
    assert nested["parentSpanId"] == root["spanId"]
    assert "parentSpanId" not in root
    assert int(root["startTimeUnixNano"]) <= int(nested["startTimeUnixNano"])
    assert int(nested["endTimeUnixNano"]) <= int(root["endTimeUnixNano"])
    assert "private" not in json.dumps(spans)
    attrs = {attribute["key"]: attribute["value"] for attribute in nested["attributes"]}
    assert attrs["langfuse.observation.type"] == {"stringValue": "span"}
    assert attrs["langfuse.observation.metadata.chunk_count"] == {"intValue": "2"}


def test_answer_generation_correlates_only_the_actual_provider_response_digest(recorder: TraceRecorder) -> None:
    """Generation exposes safe physical correlation without source, provider identity or invented usage."""
    response_id = "resp_private_actual_provider_response"
    with trace_stage("answer_generation", recorder=recorder, run_id="actual-plan", job_id="actual-attempt") as span:
        span.set_provider_response(response_id)
    assert recorder.flush(timeout=1)
    event = recorder.snapshot()[0]
    assert event.provider_response_hash == sha256(response_id.encode()).hexdigest()
    assert event.run_id and event.job_id
    assert event.token_count is None
    assert response_id not in json.dumps(event.to_dict())


def test_generation_exports_canonical_categories_cost_and_typed_booleans_without_raw_call_data(
    recorder: TraceRecorder,
) -> None:
    """A confirmed physical call uses the existing safe accounting projection and actual generation type."""
    call = AgentCall(
        call_id="private-call",
        case_id="private-case",
        actual_model="private-model",
        requests=1,
        estimated_cost_usd="0.01",
        estimated_cost_kind="exact_categories",
        usage=AgentUsage(
            input_tokens=10,
            ordinary_input_tokens=6,
            cached_read_tokens=4,
            cached_write_tokens=0,
            output_tokens=3,
            reasoning_tokens=2,
            total_tokens=13,
        ),
    )
    with trace_stage("answer_generation", recorder=recorder) as span:
        span.set_provider_usage(call=call, requested_model="private-model")
    assert recorder.flush(timeout=1)
    event = recorder.snapshot()[0]
    assert event.provider_usage_status == "observed"
    assert "private" not in json.dumps(event.to_dict())
    batches: list[list[dict[str, Any]]] = []

    class Sink:
        def send(self, spans: list[dict[str, object]]) -> None:
            batches.append(spans)

    StageOtlpExporter(sink=Sink()).export((event,))
    attributes = {item["key"]: item["value"] for item in batches[0][0]["attributes"]}
    prefix = "langfuse.observation.metadata."
    assert attributes["langfuse.observation.type"] == {"stringValue": "generation"}
    assert attributes[prefix + "usage_cached_read_tokens"] == {"intValue": "4"}
    assert attributes[prefix + "usage_reasoning_tokens"] == {"intValue": "2"}
    assert attributes[prefix + "estimated_cost_usd"] == {"stringValue": "0.01"}
    assert attributes[prefix + "duration_known"] == {"boolValue": False}
    assert "private" not in json.dumps(batches)


def test_invalid_optional_generation_metadata_cannot_replace_the_actual_operation(recorder: TraceRecorder) -> None:
    """An invalid copied DTO becomes an explicit observation omission without exposing the rejected input."""
    call = AgentCall(call_id="private-call", case_id="private-case", requests=1).model_copy(
        update={"estimated_cost_usd": "private-secret-input"}
    )
    with trace_stage("answer_generation", recorder=recorder) as span:
        span.set_provider_usage(call=call, requested_model="private-model")
        result = "completed"
    assert result == "completed" and recorder.flush(timeout=1)
    event = recorder.snapshot()[0]
    assert event.status == "ok" and event.provider_usage is None and event.provider_usage_status == "unavailable"
    assert "private" not in json.dumps(event.to_dict())
