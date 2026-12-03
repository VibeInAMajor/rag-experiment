"""Offline checks for metadata-only export of canonical agent operations."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from filelock import FileLock

from apps.workbench.agents.journal import AgentJournal, AgentOperationsFailure
from apps.workbench.agents.operations import AgentOperations
from apps.workbench.contracts.schemas import AgentEvent, AgentRunItem
from apps.workbench.observability import agent_trace_worker
from apps.workbench.observability.agent_trace_export import (
    AgentTraceExportFailure,
    LangfuseTraceSink,
    project_agent_trace,
    project_closed_agent_trace,
)
from apps.workbench.observability.agent_trace_worker import AgentTraceWorker

_RUN_ID = "a" * 32
_MODEL = "gpt-6.1-sol"
_TIMESTAMP = datetime.now(UTC) - timedelta(minutes=1)


def _identity(**fields: Any) -> dict[str, Any]:
    return {
        "agent_id": "semantic-judge",
        "mode": "batch",
        "origin": "evaluation",
        "profile_id": "semantic-review",
        "model": _MODEL,
        "provider": "openai",
        "runtime_revision": "0.3.2",
        "prompt_revision": "judge_evidence/6",
        "schema_revision": "judge_evidence/6",
        "cache_mode": "provider_default",
        **fields,
    }


def _event(sequence: int, kind: str, **fields: Any) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "scope": "local-operator",
        "run_id": _RUN_ID,
        "sequence": sequence,
        "timestamp": (_TIMESTAMP + timedelta(seconds=sequence)).isoformat(),
        "kind": kind,
        **fields,
    }


def _call(**fields: Any) -> dict[str, Any]:
    return {
        "call_id": "physical-call-1",
        "case_id": "case-1",
        "mode": "judge_evidence",
        "actual_model": _MODEL,
        "requests": 1,
        "elapsed_ms": 750,
        "usage": {
            "input_tokens": 19,
            "ordinary_input_tokens": 10,
            "cached_read_tokens": 5,
            "cached_write_tokens": 4,
            "output_tokens": 7,
            "reasoning_tokens": 2,
        },
        "estimated_cost_usd": "0.0001425",
        "estimated_cost_kind": "exact_categories",
        "cache_layout_revision": "static-developer/v1",
        "wire_request_bytes": 2048,
        "estimated_cache_prefix_tokens": 10,
        **fields,
    }


def _write_run(root: Path, events: list[dict[str, Any]], *, run_id: str = _RUN_ID, tail: str = "") -> Path:
    directory = root / "runs"
    directory.mkdir(exist_ok=True)
    path = directory / f"{run_id}.jsonl"
    path.write_text("".join(json.dumps(event) + "\n" for event in events) + tail, encoding="utf-8")
    return path


def _projected(root: Path, events: list[dict[str, Any]]) -> tuple[AgentRunItem, tuple[AgentEvent, ...]]:
    _write_run(root, events)
    item, projected, _, _, _ = AgentOperations(str(root)).run(_RUN_ID, limit=1000, cursor=None)
    return item, tuple(projected)


def _completed_events(**call_fields: Any) -> list[dict[str, Any]]:
    return [
        _event(1, "run_queued", stage="queued", run=_identity()),
        _event(2, "run_started", stage="admission"),
        _event(3, "call_completed", stage="provider_response", status="completed", call=_call(**call_fields)),
        _event(4, "run_finished", stage="finalizing", status="completed"),
    ]


def _attributes(span: dict[str, Any]) -> dict[str, Any]:
    values = {}
    for attribute in span["attributes"]:
        encoded = attribute["value"]
        values[attribute["key"]] = int(encoded["intValue"]) if "intValue" in encoded else next(iter(encoded.values()))
    return values


def _observations(spans: list[dict[str, Any]], kind: str) -> list[dict[str, Any]]:
    return [span for span in spans if _attributes(span)["langfuse.observation.type"] == kind]


def test_one_trace_and_one_generation_survive_exact_and_semantic_replays(tmp_path: Path) -> None:
    """Replay and checkpoint progress cannot be reported as additional paid generations."""
    events = _completed_events()
    events.pop()
    duplicate = {**events[-1], "sequence": 4, "timestamp": _event(4, "run_started")["timestamp"]}
    blocked = _event(
        5,
        "call_completed",
        status="blocked",
        reason="EGRESS_DISABLED",
        call=_call(call_id="call-rejected", case_id="case-rejected", requests=0),
    )
    reused = _event(6, "checkpoint_reused", case_id="case-reused", reason="CHECKPOINT_REUSED")
    events.extend([events[-1], duplicate, blocked, reused, _event(7, "run_finished", status="completed")])
    item, canonical = _projected(tmp_path, events)
    spans = project_agent_trace(item, canonical)
    root = _observations(spans, "agent")
    generations = _observations(spans, "generation")
    assert len(root) == len(generations) == item.physical_requests == 1
    assert {span["traceId"] for span in spans} == {root[0]["traceId"]}
    assert generations[0]["parentSpanId"] == root[0]["spanId"]
    assert len({span["spanId"] for span in spans}) == len(spans)
    assert project_agent_trace(item, canonical) == spans
    assert _observations(project_agent_trace(item, canonical), "generation")[0]["spanId"] == generations[0]["spanId"]


def test_unobserved_additive_metadata_preserves_legacy_span_ids_and_payload(tmp_path: Path) -> None:
    """Missing new observations do not alter immutable historical span fingerprints."""
    item, canonical = _projected(tmp_path, _completed_events())
    legacy = project_agent_trace(item, canonical)
    item, canonical = _projected(
        tmp_path, _completed_events(cache=None, input_measurement=None, quota=None, accounting=None)
    )
    assert project_agent_trace(item, canonical) == legacy


def test_new_observations_export_only_finite_validated_metadata(tmp_path: Path) -> None:
    """Forward bounded resource evidence, hashing arbitrary pricing labels before egress."""
    private = "customer-private-pricing-label"
    item, canonical = _projected(
        tmp_path,
        _completed_events(
            estimated_cost_usd="0.00000275",
            cache={
                "schema_version": 1,
                "policy_revision": "explicit-30m/v2",
                "policy_fingerprint": "a" * 64,
                "layout_revision": "scoped-reference/v1",
                "requested_layout": "scoped-reference",
                "eligibility": "eligible",
                "scope_hash": "b" * 64,
                "prefix_tokens": 1300,
            },
            input_measurement={
                "schema_version": 1,
                "wire_bytes": 1500,
                "instructions_bytes": 200,
                "schema_bytes": 100,
                "input_bytes": 1000,
                "estimated_input_tokens": 350,
                "token_estimate_method": "utf8-upper-bound/v1",
                "estimates_additive": False,
                "billable": False,
            },
            quota={
                "schema_version": 1,
                "source": "provider_headers/v1",
                "request_remaining": 7,
                "retry_after_seconds": 2.5,
            },
            accounting={
                "schema_version": 1,
                "policy_revision": "usage-accounting/v2",
                "tariff_fingerprint": "c" * 64,
                "pricing_version": private,
                "regional_allowance": "1.10",
                "currency": "USD",
                "cost_is_invoice": False,
                "estimated_without_cache_usd": "0.00000220",
                "estimated_net_savings_usd": "-0.00000055",
                "savings_basis": "exact_categories",
            },
        ),
    )
    spans = project_agent_trace(item, canonical)
    attrs = _attributes(_observations(spans, "generation")[0])
    prefix = "langfuse.observation.metadata."
    assert attrs[prefix + "cache_prefix_tokens"] == 1300
    assert attrs[prefix + "input_measurement_wire_bytes"] == 1500
    assert attrs[prefix + "input_measurement_billable"] is False
    assert attrs[prefix + "quota_request_remaining"] == 7
    assert attrs[prefix + "quota_retry_after_seconds"] == 2.5
    assert attrs[prefix + "accounting_estimated_net_savings_usd"] == "-0.00000055"
    assert private not in json.dumps(spans)
    assert prefix + "accounting_pricing_version_hash" in attrs
    assert prefix + "accounting_pricing_version" not in attrs


@pytest.mark.parametrize("section", ["cache", "input_measurement", "quota", "accounting"])
def test_raw_provider_extensions_cannot_enter_export_projection(tmp_path: Path, section: str) -> None:
    """A producer cannot smuggle arbitrary dictionaries through a newly supported observation."""
    with pytest.raises(AgentOperationsFailure, match="AGENT_RUN_UNAVAILABLE"):
        _projected(tmp_path, _completed_events(**{section: {"raw_prompt": "private-source-sentinel"}}))


def test_paid_failed_call_remains_a_generation_with_safe_diagnostics(tmp_path: Path) -> None:
    """Output validation failure does not erase the provider call or its actual resource usage."""
    events = _completed_events()
    events[2].update(
        status="failed",
        reason="INVALID_OUTPUT",
        stage="output_validation",
        diagnostic={"stage": "output_schema", "reason": "schema_literal_error", "validation": "failed"},
    )
    item, canonical = _projected(tmp_path, events)
    generation = _observations(project_agent_trace(item, canonical), "generation")[0]
    assert generation["status"]["code"] == 2
    assert int(generation["endTimeUnixNano"]) - int(generation["startTimeUnixNano"]) == 750_000_000
    assert "INVALID_OUTPUT" in json.dumps(generation)
    assert "schema_literal_error" in json.dumps(generation)


def test_unfinished_run_is_not_exported_as_a_finished_observation(tmp_path: Path) -> None:
    """Incomplete timing stays in the local journal until the immutable run has ended."""
    item, canonical = _projected(tmp_path, _completed_events()[:-1])
    assert project_agent_trace(item, canonical) == []


def test_private_identifiers_never_cross_the_allowlist(tmp_path: Path) -> None:
    """Even schema-valid arbitrary labels are private outside the local operations boundary."""
    private = "customer-private-marker"
    events = _completed_events(
        call_id=f"call-{private}",
        case_id=f"case-{private}",
        provider_request_id=f"request-{private}",
        mode=private,
        actual_model=private,
    )
    events[0]["run"] = _identity(
        agent_id=f"agent-{private}",
        mode=private,
        profile_id=f"profile-{private}",
        model=private,
        provider=private,
        runtime_revision=f"runtime-{private}",
        prompt_revision=f"prompt/{private}",
        schema_revision=f"schema/{private}",
        cache_mode=private,
        selection_revision=f"selection-{private}",
    )
    item, canonical = _projected(tmp_path, events)
    serialized = json.dumps(project_agent_trace(item, canonical))
    assert private not in serialized
    assert _RUN_ID not in serialized
    for forbidden in ("input", "output", "prompt", "completion", "api_key", "authorization"):
        assert f'"{forbidden}"' not in serialized


def test_langfuse_sink_sends_only_otlp_without_instrumenting_itself(tmp_path: Path) -> None:
    """Send one bounded OTLP request to the explicitly configured collector using Basic auth."""
    captured: list[httpx.Request] = []

    def receive(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, json={})

    sink = LangfuseTraceSink(
        base_url="https://collector.example",
        public_key="public-key",
        secret_key="private-key",
        transport=httpx.MockTransport(receive),
    )
    item, canonical = _projected(tmp_path, _completed_events())
    spans = project_agent_trace(item, canonical)
    try:
        sink.send([])
        assert not captured
        sink.send(spans)
    finally:
        sink.close()
    assert len(captured) == 1
    request = captured[0]
    assert str(request.url) == "https://collector.example/api/public/otel/v1/traces"
    assert request.headers["authorization"].startswith("Basic ")
    assert request.headers["x-langfuse-ingestion-version"] == "4"
    payload = json.loads(request.content)
    assert payload["resourceSpans"][0]["scopeSpans"][0]["spans"] == spans
    assert "private-key" not in request.content.decode()


def test_failed_generation_preserves_exact_canonical_usage_and_cost(tmp_path: Path) -> None:
    """Copy observed accounting as metadata without model-derived pricing or invented category counts."""
    events = _completed_events()
    events[2].update(status="failed", reason="INVALID_OUTPUT")
    item, canonical = _projected(tmp_path, events)
    spans = project_agent_trace(item, canonical)
    attrs = _attributes(_observations(spans, "generation")[0])
    prefix = "langfuse.observation.metadata."
    for key, expected in {
        "requests": 1,
        "usage_input_tokens": 19,
        "usage_ordinary_input_tokens": 10,
        "usage_cached_read_tokens": 5,
        "usage_cached_write_tokens": 4,
        "usage_output_tokens": 7,
        "usage_reasoning_tokens": 2,
        "usage_total_tokens": 26,
        "estimated_cost_usd": "0.0001425",
        "estimated_cost_kind": "exact_categories",
        "cache_layout_revision": "static-developer/v1",
        "wire_request_bytes": 2048,
    }.items():
        assert attrs[prefix + key] == expected
    assert "langfuse.observation.model.name" not in attrs
    assert "langfuse.observation.cost_details" not in attrs
    root_attrs = _attributes(_observations(spans, "agent")[0])
    assert prefix + "estimated_cost_usd" not in root_attrs
    assert prefix + "usage_input_tokens" not in root_attrs


@pytest.mark.parametrize("cost_kind", [None, "conservative_upper_bound"])
def test_unknown_usage_categories_and_cost_basis_remain_explicit(tmp_path: Path, cost_kind: str | None) -> None:
    """Missing cached and reasoning counts cannot be changed to zero or used for inferred pricing."""
    item, canonical = _projected(
        tmp_path,
        _completed_events(
            usage={"input_tokens": 100, "output_tokens": 7},
            estimated_cost_usd="0.001" if cost_kind is not None else None,
            estimated_cost_kind=cost_kind,
        ),
    )
    attrs = _attributes(_observations(project_agent_trace(item, canonical), "generation")[0])
    prefix = "langfuse.observation.metadata."
    assert attrs[prefix + "usage_input_tokens"] == 100
    assert prefix + "usage_cached_read_tokens" not in attrs
    assert prefix + "usage_cached_write_tokens" not in attrs
    assert prefix + "usage_reasoning_tokens" not in attrs
    if cost_kind is None:
        assert prefix + "estimated_cost_usd" not in attrs
        assert prefix + "estimated_cost_kind" not in attrs
    else:
        assert attrs[prefix + "estimated_cost_usd"] == "0.001"
        assert attrs[prefix + "estimated_cost_kind"] == cost_kind


def test_model_mismatch_uses_existing_projection_to_remove_untrusted_cost(tmp_path: Path) -> None:
    """Telemetry cannot restore cost evidence which the canonical operations projection rejected."""
    item, canonical = _projected(tmp_path, _completed_events(actual_model="other-model"))
    attrs = _attributes(_observations(project_agent_trace(item, canonical), "generation")[0])
    prefix = "langfuse.observation.metadata."
    assert attrs[prefix + "reason"] == "MODEL_MISMATCH"
    assert prefix + "estimated_cost_usd" not in attrs
    assert attrs[prefix + "usage_input_tokens"] == 19


@pytest.mark.parametrize(
    ("status", "code"),
    [
        (401, "TRACE_COLLECTOR_REJECTED"),
        (429, "TRACE_COLLECTOR_UNAVAILABLE"),
        (500, "TRACE_COLLECTOR_REJECTED"),
        (502, "TRACE_COLLECTOR_UNAVAILABLE"),
        (503, "TRACE_COLLECTOR_UNAVAILABLE"),
        (504, "TRACE_COLLECTOR_UNAVAILABLE"),
        (207, "TRACE_PARTIAL_ACCEPTANCE"),
    ],
)
def test_collector_rejections_are_safe_and_do_not_acknowledge_records(tmp_path: Path, status: int, code: str) -> None:
    """A rejected or partially accepted batch cannot be acknowledged as fully exported."""
    item, canonical = _projected(tmp_path, _completed_events())
    sink = LangfuseTraceSink(
        base_url="https://collector.example",
        public_key="public-key",
        secret_key="private-key",
        transport=httpx.MockTransport(lambda _request: httpx.Response(status, json={"error": "private-error-content"})),
    )
    try:
        with pytest.raises(AgentTraceExportFailure) as failure:
            sink.send(project_agent_trace(item, canonical))
    finally:
        sink.close()
    assert failure.value.code == code
    assert "private-error-content" not in str(failure.value)
    assert "private-key" not in str(failure.value)


@pytest.mark.parametrize(
    "response",
    [
        {"partialSuccess": {"rejectedSpans": "1"}},
        {"partialSuccess": {"rejectedSpans": "0"}},
        {"partialSuccess": {"errorMessage": "private-error"}},
        {"partialSuccess": {"errorMessage": ""}},
    ],
)
def test_otlp_partial_success_is_not_a_complete_batch_ack(tmp_path: Path, response: dict[str, Any]) -> None:
    """HTTP success with rejected spans is retried using stable span IDs."""
    item, canonical = _projected(tmp_path, _completed_events())
    sink = LangfuseTraceSink(
        base_url="https://collector.example",
        public_key="public-key",
        secret_key="private-key",
        transport=httpx.MockTransport(lambda _request: httpx.Response(200, json=response)),
    )
    try:
        with pytest.raises(AgentTraceExportFailure, match="TRACE_PARTIAL_ACCEPTANCE"):
            sink.send(project_agent_trace(item, canonical))
    finally:
        sink.close()


def test_timeout_drops_private_transport_details(tmp_path: Path) -> None:
    """Network failures expose only a stable diagnostic code to local callers."""
    item, canonical = _projected(tmp_path, _completed_events())

    def timeout(_request: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("private-timeout-message")

    sink = LangfuseTraceSink(
        base_url="https://collector.example",
        public_key="public-key",
        secret_key="private-key",
        transport=httpx.MockTransport(timeout),
    )
    try:
        with pytest.raises(AgentTraceExportFailure) as failure:
            sink.send(project_agent_trace(item, canonical))
    finally:
        sink.close()
    assert "private-timeout-message" not in str(failure.value)


class _RecordingSink:
    def __init__(self, *, fail: bool = False) -> None:
        self.batches: list[list[dict[str, object]]] = []
        self.fail = fail

    def send(self, spans: list[dict[str, object]]) -> None:
        self.batches.append(spans)
        if self.fail:
            raise RuntimeError("private-collector-failure")


def _worker(root: Path, sink: _RecordingSink, *, batch_size: int = 64, incremental: bool = False) -> AgentTraceWorker:
    return AgentTraceWorker(
        journal=AgentJournal(str(root)),
        cursor_path=root / "trace-cursor.json",
        sink=sink,
        destination_id="test-collector",
        batch_size=batch_size,
        incremental=incremental,
    )


def test_bounded_batches_resume_after_restart_without_duplicate_span_ids(tmp_path: Path) -> None:
    """Persist acknowledgements after each batch, then continue from that exact offset."""
    item, canonical = _projected(tmp_path, _completed_events())
    expected = project_agent_trace(item, canonical)
    sink = _RecordingSink()
    worker = _worker(tmp_path, sink, batch_size=2)
    first = worker.poll()
    assert first.exported_spans == min(2, len(expected))
    assert len(sink.batches) == 1 and len(sink.batches[0]) <= 2
    restarted = _worker(tmp_path, sink, batch_size=2)
    for _ in range(len(expected)):
        restarted.poll()
    exported = [span for batch in sink.batches for span in batch]
    assert exported == expected
    assert len({span["spanId"] for span in exported}) == len(expected)
    assert restarted.poll().exported_spans == 0


def test_collector_failure_retries_identical_ids_and_leaves_journal_intact(tmp_path: Path) -> None:
    """A collector outage neither mutates paid work nor advances the local acknowledgement."""
    journal_path = _write_run(tmp_path, _completed_events())
    original = journal_path.read_bytes()
    sink = _RecordingSink(fail=True)
    first = _worker(tmp_path, sink).poll()
    assert first.exported_spans == 0 and first.failed_runs == 1
    assert journal_path.read_bytes() == original
    failed_batch = sink.batches[0]
    sink.fail = False
    second = _worker(tmp_path, sink).poll()
    assert second.exported_spans == len(failed_batch)
    assert sink.batches[1] == failed_batch
    assert _worker(tmp_path, sink).poll().exported_spans == 0
    assert journal_path.read_bytes() == original


@pytest.mark.parametrize("code", ["TRACE_PARTIAL_ACCEPTANCE", "TRACE_COLLECTOR_REJECTED", "INVALID_TRACE_RESPONSE"])
def test_nonretryable_ack_is_frozen_across_restart_without_starving_other_runs(tmp_path: Path, code: str) -> None:
    """Persist ambiguous or permanent rejection without replaying the rejected batch automatically."""
    rejected_id = "0" * 32
    rejected_events = [{**event, "run_id": rejected_id} for event in _completed_events()]
    rejected_path = _write_run(tmp_path, rejected_events, run_id=rejected_id)
    healthy_path = _write_run(tmp_path, _completed_events())
    original = rejected_path.read_bytes(), healthy_path.read_bytes()

    class RejectFirstBatch(_RecordingSink):
        def send(self, spans: list[dict[str, object]]) -> None:
            super().send(spans)
            if len(self.batches) == 1:
                raise AgentTraceExportFailure(code)

    sink = RejectFirstBatch()
    worker = _worker(tmp_path, sink)
    first = worker.poll()
    assert first.quarantined_runs == 1 and first.exported_spans > 0
    assert len(sink.batches) == 2
    cursor = json.loads((tmp_path / "trace-cursor.json").read_text(encoding="utf-8"))
    assert sorted(record["offset"] for record in cursor["runs"].values()) == [0, len(sink.batches[1])]
    for mirror in (worker, _worker(tmp_path, sink)):
        next_poll = mirror.poll()
        assert next_poll.quarantined_runs == 1 and next_poll.exported_spans == 0
        assert len(sink.batches) == 2
    assert (rejected_path.read_bytes(), healthy_path.read_bytes()) == original


def test_incomplete_journal_tail_defers_export_and_recovers_when_run_finishes(tmp_path: Path) -> None:
    """The journal's committed prefix stays readable while concurrent writes have an incomplete tail."""
    path = _write_run(tmp_path, _completed_events()[:-1], tail='{"incomplete":')
    sink = _RecordingSink()
    worker = _worker(tmp_path, sink)
    first = worker.poll()
    assert first.exported_spans == 0 and first.deferred_runs == 1
    assert sink.batches == []
    _write_run(tmp_path, _completed_events())
    assert path.exists()
    assert worker.poll().exported_spans > 0


def test_incremental_closed_calls_export_before_completion_and_append_only_the_real_root(tmp_path: Path) -> None:
    """Live usage becomes visible without inventing a finished run or repeating paid generations."""
    active = _completed_events()[:-1]
    item, canonical = _projected(tmp_path, active)
    expected_active = project_closed_agent_trace(item, canonical)
    sink = _RecordingSink()
    worker = _worker(tmp_path, sink, incremental=True, batch_size=1)
    assert worker.poll().exported_spans == 1
    assert sink.batches[0] == expected_active
    assert _observations(expected_active, "agent") == []
    assert len(_observations(expected_active, "generation")) == 1
    assert worker.poll().exported_spans == 0
    item, canonical = _projected(tmp_path, _completed_events())
    expected = project_closed_agent_trace(item, canonical)
    restarted = _worker(tmp_path, sink, incremental=True, batch_size=1)
    assert restarted.poll().exported_spans == 1
    assert restarted.poll().exported_spans == 0
    exported = [span for batch in sink.batches for span in batch]
    assert exported == expected
    assert expected[:-1] == expected_active
    assert expected[-1] == project_agent_trace(item, canonical)[0]
    assert len({span["spanId"] for span in exported}) == len(exported)
    assert expected[0]["parentSpanId"] == expected[-1]["spanId"]


def test_incremental_partial_tail_recovers_without_exporting_pending_calls(tmp_path: Path) -> None:
    """Only committed complete observations leave the journal while a writer appends a record."""
    active = _completed_events()[:-1]
    pending = _event(
        4,
        "call_pending",
        call={"call_id": "pending", "case_id": "pending", "mode": "judge_evidence", "reserve_usd": "0.4"},
    )
    _write_run(tmp_path, [*active, pending], tail='{"sequence":5,"private-source":"')
    sink = _RecordingSink()
    worker = _worker(tmp_path, sink, incremental=True)
    assert worker.poll().exported_spans == 1
    assert len(_observations(sink.batches[0], "generation")) == 1
    assert "private-source" not in json.dumps(sink.batches)
    _write_run(tmp_path, [*active, pending, _event(5, "run_finished", status="interrupted")])
    assert worker.poll().exported_spans == 1
    assert len(_observations(sink.batches[-1], "agent")) == 1
    assert worker.poll().exported_spans == 0


def test_incremental_failed_physical_call_and_reuse_preserve_accounting_boundaries(tmp_path: Path) -> None:
    """A paid failure remains one generation; pre-egress refusal and cache replay remain free events."""
    events = _completed_events()[:-1]
    events[-1].update(status="failed", reason="INVALID_OUTPUT")
    events.extend(
        [
            _event(
                4,
                "call_completed",
                status="blocked",
                reason="EGRESS_DISABLED",
                call={"call_id": "blocked", "case_id": "blocked", "mode": "judge_evidence", "requests": 0},
            ),
            _event(5, "checkpoint_reused", case_id="reused", reason="CHECKPOINT_REUSED"),
        ]
    )
    _write_run(tmp_path, events)
    sink = _RecordingSink()
    assert _worker(tmp_path, sink, incremental=True).poll().exported_spans == 3
    (generation,) = _observations(sink.batches[0], "generation")
    assert generation["status"] == {"code": 2}
    assert _attributes(generation)["langfuse.observation.metadata.estimated_cost_usd"] == "0.0001425"
    assert len(_observations(sink.batches[0], "event")) == 2
    assert _observations(sink.batches[0], "agent") == []


@pytest.mark.parametrize("change", ["call", "skipped_event", "truncate"])
def test_incremental_acknowledged_journal_prefix_cannot_change(tmp_path: Path, change: str) -> None:
    """Even skipped queued/start events are covered by the immutable committed-prefix digest."""
    active = _completed_events()[:-1]
    _write_run(tmp_path, active)
    sink = _RecordingSink()
    worker = _worker(tmp_path, sink, incremental=True)
    assert worker.poll().exported_spans == 1
    if change == "call":
        active[-1]["call"]["elapsed_ms"] = 751
    elif change == "skipped_event":
        active[1]["stage"] = "provider"
    else:
        active.pop()
    _write_run(tmp_path, active)
    result = _worker(tmp_path, sink, incremental=True).poll()
    assert result.quarantined_runs == 1 and result.exported_spans == 0
    assert len(sink.batches) == 1


def test_incremental_acknowledged_span_projection_cannot_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Projection code changes cannot silently mutate already delivered accounting under stable IDs."""
    _write_run(tmp_path, _completed_events()[:-1])
    sink = _RecordingSink()
    worker = _worker(tmp_path, sink, incremental=True)
    assert worker.poll().exported_spans == 1

    def changed(item: AgentRunItem, events: tuple[AgentEvent, ...]) -> list[dict[str, object]]:
        spans = project_closed_agent_trace(item, events)
        spans[0]["name"] = "changed"
        return spans

    monkeypatch.setattr(agent_trace_worker, "project_closed_agent_trace", changed)
    result = worker.poll()
    assert result.quarantined_runs == 1 and result.exported_spans == 0
    assert len(sink.batches) == 1


def test_incremental_prefix_rejection_reports_a_finite_reason_without_private_history(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """Operators can distinguish immutable-history rejection without exposing journal identifiers or values."""
    events = _completed_events()[:-1]
    _write_run(tmp_path, events)
    sink = _RecordingSink()
    worker = _worker(tmp_path, sink, incremental=True)
    assert worker.poll().exported_spans == 1
    events[0]["run"]["profile_id"] = "private-profile-sentinel"
    _write_run(tmp_path, events)
    with caplog.at_level("INFO", logger="workbench.api"):
        assert worker.poll().quarantined_runs == 1
    (record,) = [json.loads(item.message) for item in caplog.records if "agent_trace_run" in item.message]
    assert record["reason"] == "TRACE_JOURNAL_PREFIX_CHANGED" and record["status"] == "quarantined"
    assert len(record["run_hash"]) == 64
    assert "private-profile-sentinel" not in caplog.text and _RUN_ID not in caplog.text


def test_incremental_first_ambiguous_send_retains_projection_policy_through_completion(tmp_path: Path) -> None:
    """An uncertain collector response cannot switch from the closed-event stream to root-first replay."""
    _write_run(tmp_path, _completed_events()[:-1])
    sink = _RecordingSink(fail=True)
    assert _worker(tmp_path, sink, incremental=True, batch_size=1).poll().failed_runs == 1
    cursor = json.loads((tmp_path / "trace-cursor.json").read_bytes())
    (record,) = cursor["runs"].values()
    assert record["projection"] == "closed-events/v1" and record["offset"] == 0
    _write_run(tmp_path, _completed_events())
    sink.fail = False
    worker = _worker(tmp_path, sink, incremental=True, batch_size=1)
    assert worker.poll().exported_spans == 1
    assert sink.batches[1] == sink.batches[0]
    assert worker.poll().exported_spans == 1
    assert len(_observations(sink.batches[-1], "agent")) == 1
    assert worker.poll().exported_spans == 0


@pytest.mark.parametrize("code", ["TRACE_PARTIAL_ACCEPTANCE", "TRACE_COLLECTOR_REJECTED", "INVALID_TRACE_RESPONSE"])
def test_incremental_permanent_ack_failure_stays_blocked_after_append_and_restart(tmp_path: Path, code: str) -> None:
    """Partial or permanent rejection retains its old offset and does not authorize a hidden retry."""

    class Rejected(_RecordingSink):
        def send(self, spans: list[dict[str, object]]) -> None:
            super().send(spans)
            raise AgentTraceExportFailure(code)

    _write_run(tmp_path, _completed_events()[:-1])
    sink = Rejected()
    assert _worker(tmp_path, sink, incremental=True).poll().quarantined_runs == 1
    _write_run(tmp_path, _completed_events())
    result = _worker(tmp_path, sink, incremental=True).poll()
    assert result.quarantined_runs == 1 and result.exported_spans == 0
    assert len(sink.batches) == 1


def test_incremental_opt_in_preserves_legacy_terminal_cursor_and_closed_payload(tmp_path: Path) -> None:
    """Enabling active export never resets or replays a previously acknowledged historical run."""
    _write_run(tmp_path, _completed_events())
    sink = _RecordingSink()
    assert _worker(tmp_path, sink).poll().exported_spans > 0
    cursor = (tmp_path / "trace-cursor.json").read_bytes()
    assert _worker(tmp_path, sink, incremental=True).poll().exported_spans == 0
    assert (tmp_path / "trace-cursor.json").read_bytes() == cursor
    assert len(sink.batches) == 1


def test_disabling_incremental_defers_active_run_but_finishes_its_original_stream(tmp_path: Path) -> None:
    """Rollback pauses active delivery and still prevents duplicate children at later real completion."""
    _write_run(tmp_path, _completed_events()[:-1])
    sink = _RecordingSink()
    assert _worker(tmp_path, sink, incremental=True).poll().exported_spans == 1
    paused = _worker(tmp_path, sink).poll()
    assert paused.deferred_runs == 1 and paused.exported_spans == 0
    _write_run(tmp_path, _completed_events())
    assert _worker(tmp_path, sink).poll().exported_spans == 1
    assert len(_observations(sink.batches[-1], "agent")) == 1
    assert len([span for batch in sink.batches for span in _observations(batch, "generation")]) == 1


def test_invalid_incremental_configuration_fails_before_opening_collector(monkeypatch: pytest.MonkeyPatch) -> None:
    """The explicit active-run switch cannot be inferred from an arbitrary configuration value."""

    def unexpected(**_kwargs: Any) -> Any:
        pytest.fail("Invalid incremental configuration initialized collector I/O")

    monkeypatch.setattr(agent_trace_worker, "LangfuseTraceSink", unexpected)
    with pytest.raises(ValueError):
        agent_trace_worker._configured_worker(
            {
                "WORKBENCH_AGENT_OPERATIONS_DIR": "unused",
                "WORKBENCH_AGENT_TRACE_URL": "http://127.0.0.1:3001",
                "LANGFUSE_PUBLIC_KEY": "public",
                "LANGFUSE_SECRET_KEY": "secret",
                "WORKBENCH_AGENT_TRACE_INCREMENTAL": "yes",
            }
        )


def test_changed_acknowledged_history_is_quarantined_without_reexport(tmp_path: Path) -> None:
    """A historical edit cannot silently change previously exported usage under a stable ID."""
    _write_run(tmp_path, _completed_events())
    sink = _RecordingSink()
    assert _worker(tmp_path, sink, batch_size=1).poll().exported_spans == 1
    _write_run(tmp_path, _completed_events(elapsed_ms=751))
    result = _worker(tmp_path, sink, batch_size=1).poll()
    assert result.exported_spans == 0 and result.quarantined_runs == 1
    assert len(sink.batches) == 1


def test_corrupt_cursor_cannot_reset_acknowledged_history(tmp_path: Path) -> None:
    """Malformed state fails closed for export rather than starting over with a new offset."""
    _write_run(tmp_path, _completed_events())
    sink = _RecordingSink()
    assert _worker(tmp_path, sink, batch_size=1).poll().exported_spans == 1
    (tmp_path / "trace-cursor.json").write_text('{"schema_version":1,"runs":', encoding="utf-8")
    failed = _worker(tmp_path, sink).poll()
    assert failed.failed_runs == 1 and failed.exported_spans == 0
    assert len(sink.batches) == 1


def test_cursor_is_bound_to_both_journal_source_and_collector(tmp_path: Path) -> None:
    """A cursor from another journal or destination cannot skip or replay local history."""
    _write_run(tmp_path, _completed_events())
    sink = _RecordingSink()
    assert _worker(tmp_path, sink, batch_size=1).poll().exported_spans == 1
    destination_change = AgentTraceWorker(
        journal=AgentJournal(str(tmp_path)),
        cursor_path=tmp_path / "trace-cursor.json",
        sink=sink,
        destination_id="another-collector",
    )
    assert destination_change.poll().failed_runs == 1
    other = tmp_path / "other-journal"
    other.mkdir()
    _write_run(other, _completed_events())
    source_change = AgentTraceWorker(
        journal=AgentJournal(str(other)),
        cursor_path=tmp_path / "trace-cursor.json",
        sink=sink,
        destination_id="test-collector",
    )
    assert source_change.poll().failed_runs == 1
    assert len(sink.batches) == 1


def test_invalid_timeline_is_quarantined_without_blocking_other_runs(tmp_path: Path) -> None:
    """One schema-valid but impossible trace must not starve independent healthy journals."""
    invalid_id = "0" * 32
    bad_events = [{**event, "run_id": invalid_id, "timestamp": "1969-01-01T00:00:00Z"} for event in _completed_events()]
    _write_run(tmp_path, bad_events, run_id=invalid_id)
    _write_run(tmp_path, _completed_events())
    sink = _RecordingSink()
    result = _worker(tmp_path, sink).poll()
    assert result.quarantined_runs == 1
    assert result.failed_runs == 0 and result.exported_spans > 0
    assert len(sink.batches) == 1


def test_busy_cursor_defers_without_waiting_or_sending(tmp_path: Path) -> None:
    """Concurrent workers cannot both deliver or overwrite progress for the same cursor."""
    _write_run(tmp_path, _completed_events())
    sink = _RecordingSink()
    worker = _worker(tmp_path, sink)
    with FileLock(str(tmp_path / "trace-cursor.json.lock"), timeout=0):
        result = worker.poll()
    assert result.deferred_runs == 1 and result.exported_spans == 0
    assert sink.batches == []


@pytest.mark.parametrize(
    "url",
    [
        "http://collector.example",
        "https://user:password@collector.example",
        "https://collector.example/private-path",
        "https://collector.example?token=private",
        "https://collector.example#private",
        "https://collector.example:0",
    ],
)
def test_unsafe_collector_configuration_is_rejected_without_network(url: str) -> None:
    """Remote cleartext, embedded credentials and arbitrary URL payloads cannot become telemetry egress."""
    with pytest.raises(AgentTraceExportFailure) as failure:
        LangfuseTraceSink(base_url=url, public_key="public-key", secret_key="private-key")
    assert "password" not in str(failure.value)
    assert "private" not in str(failure.value)


def test_export_batch_and_response_size_limits_are_enforced(tmp_path: Path) -> None:
    """Bound collector work and response allocation even for an uncooperative exporter."""
    item, canonical = _projected(tmp_path, _completed_events())
    spans = project_agent_trace(item, canonical)
    captured: list[httpx.Request] = []

    def oversized_response(request: httpx.Request) -> httpx.Response:
        captured.append(request)
        return httpx.Response(200, content=b"x" * (16 * 1024 + 1))

    sink = LangfuseTraceSink(
        base_url="https://collector.example",
        public_key="public-key",
        secret_key="private-key",
        transport=httpx.MockTransport(oversized_response),
    )
    try:
        with pytest.raises(AgentTraceExportFailure, match="TRACE_BATCH_LIMIT"):
            sink.send([spans[0]] * 257)
        assert captured == []
        with pytest.raises(AgentTraceExportFailure, match="INVALID_TRACE_RESPONSE"):
            sink.send(spans)
    finally:
        sink.close()
    assert len(captured) == 1


def test_disabled_export_composition_never_opens_journal_or_collector(monkeypatch: pytest.MonkeyPatch) -> None:
    """Missing explicit destination configuration keeps the mirror disabled without any external work."""

    def unexpected(*_args: Any, **_kwargs: Any) -> Any:
        pytest.fail("Disabled export attempted to initialize I/O")

    monkeypatch.setattr(agent_trace_worker, "LangfuseTraceSink", unexpected)
    monkeypatch.setattr(agent_trace_worker, "AgentJournal", unexpected)
    assert agent_trace_worker._configured_worker({}) is None
    assert agent_trace_worker._configured_worker({"LANGFUSE_PUBLIC_KEY": "public-key"}) is None


def test_duplicate_ack_members_cannot_hide_partial_rejection(tmp_path: Path) -> None:
    """An ambiguous JSON object must not acknowledge a rejected collector batch."""
    item, canonical = _projected(tmp_path, _completed_events())
    response = b'{"partialSuccess":{"rejectedSpans":"1"},"partialSuccess":{}}'
    sink = LangfuseTraceSink(
        base_url="https://collector.example",
        public_key="public-key",
        secret_key="private-key",
        transport=httpx.MockTransport(lambda _request: httpx.Response(200, content=response)),
    )
    try:
        with pytest.raises(AgentTraceExportFailure, match="INVALID_TRACE_RESPONSE"):
            sink.send(project_agent_trace(item, canonical))
    finally:
        sink.close()


@pytest.mark.parametrize("missing", ["WORKBENCH_AGENT_OPERATIONS_DIR", "LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"])
def test_incomplete_export_configuration_fails_before_opening_io(
    monkeypatch: pytest.MonkeyPatch, missing: str, tmp_path: Path
) -> None:
    """A partial opt-in is an operator configuration error and cannot send a telemetry request."""

    def unexpected(*_args: Any, **_kwargs: Any) -> Any:
        pytest.fail("Incomplete export configuration attempted to initialize I/O")

    monkeypatch.setattr(agent_trace_worker, "LangfuseTraceSink", unexpected)
    monkeypatch.setattr(agent_trace_worker, "AgentJournal", unexpected)
    settings = {
        "WORKBENCH_AGENT_TRACE_URL": "https://collector.example",
        "WORKBENCH_AGENT_OPERATIONS_DIR": str(tmp_path),
        "LANGFUSE_PUBLIC_KEY": "public-key",
        "LANGFUSE_SECRET_KEY": "private-key",
    }
    settings.pop(missing)
    with pytest.raises(ValueError, match="Explicit trace configuration is incomplete"):
        agent_trace_worker._configured_worker(settings)
