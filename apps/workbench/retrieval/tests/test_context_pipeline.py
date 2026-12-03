"""Real query/packing decisions remain correlated, bounded and independent of telemetry availability."""

import hashlib
import json
from dataclasses import replace
from typing import Any

import pytest

from apps.workbench.observability.decisions import StageDecision
from apps.workbench.observability.tracing import StageEvent, StageOtlpExporter, TraceRecorder
from apps.workbench.retrieval.context_pipeline import fuse_context_observations, prepare_context
from apps.workbench.retrieval.context_selection import ContextCandidate, select_context
from apps.workbench.retrieval.hybrid import RetrievalSignal, fuse_ranked_candidates
from apps.workbench.retrieval.query_language import query_language_hint


def _candidate(identifier: str, text: str) -> ContextCandidate:
    return ContextCandidate(
        chunk_id=identifier,
        workspace_id="workspace",
        index_generation=3,
        source_id=identifier,
        source_version_id="version",
        original_source_id=identifier,
        original_sha256="a" * 64,
        char_start=0,
        char_end=len(text),
        content_sha256=hashlib.sha256(text.encode()).hexdigest(),
        content=text,
    )


@pytest.mark.parametrize(
    "query,language",
    [("What is alpha?", "en"), ("Что такое альфа?", "ru"), ("Що таке альфа?", "uk"), ("ABC 123", "unknown")],
)
def test_language_hint_is_explicit_and_does_not_claim_statistical_detection(query: str, language: str) -> None:
    """Recognize only a bounded unique question prefix, retaining uncertainty otherwise."""
    assert query_language_hint(query) == language


def test_pipeline_keeps_exact_packer_bytes_and_emits_source_free_decisions() -> None:
    """Actual selected/excluded evidence, budget and query lineage are observable without exposing their text."""
    private = "private-query-source-marker"
    candidates = (_candidate("first", private), _candidate("second", "b" * 100))
    recorder = TraceRecorder()
    try:
        observed = prepare_context(
            "What is " + private + "; why?",
            candidates,
            workspace_id="workspace",
            index_generation=3,
            budget=40,
            budget_unit="source_content",
            token_counter=len,
            tokenizer_id="chars/test",
            recorder=recorder,
        )
        original = select_context(
            candidates,
            workspace_id="workspace",
            index_generation=3,
            budget=40,
            budget_unit="source_content",
            token_counter=len,
            tokenizer_id="chars/test",
        )
        assert observed == original
        assert recorder.flush(timeout=1)
        events = recorder.snapshot()
        assert len({event.trace_id for event in events}) == 1
        assert private not in json.dumps([event.to_dict() for event in events])
        assert all(event.workspace_hash and event.index_generation_hash for event in events)
        parent = next(event for event in events if event.decision and event.decision.kind == "context_selection")
        assert parent.decision is not None
        assert (parent.decision.consumed, parent.decision.remaining) == (len(private), 40 - len(private))
        children = [event for event in events if event.decision and event.decision.kind == "context_candidate"]
        assert [event.decision.reason for event in children if event.decision] == ["selected", "budget_exceeded"]
        assert all(event.parent_span_id == parent.span_id for event in children)
    finally:
        recorder.close(timeout=1)


def test_unavailable_export_does_not_change_context_or_fusion() -> None:
    """A failing optional collector cannot turn valid context into an application failure."""

    class Unavailable:
        def export(self, _events: tuple[StageEvent, ...]) -> None:
            raise RuntimeError("private-export-response")

    recorder = TraceRecorder(exporter=Unavailable())
    candidate = _candidate("first", "alpha")
    try:
        pack = prepare_context(
            "What is alpha?",
            (candidate,),
            workspace_id="workspace",
            index_generation=3,
            budget=1000,
            token_counter=len,
            tokenizer_id="chars/test",
            recorder=recorder,
        )
        signal = RetrievalSignal("dense", "a" * 64, 1, 0.1, "cosine_distance")
        fused = fuse_context_observations(
            ((candidate, signal),), workspace_id="workspace", index_generation=3, recorder=recorder
        )
        assert pack.selected == (candidate,)
        assert fused[0].candidate == candidate
        assert recorder.flush(timeout=1)
        assert recorder.counters().export_failures > 0
    finally:
        recorder.close(timeout=1)


def test_cross_workspace_failure_remains_the_source_owners_error() -> None:
    """Functional source fences stay enforced before a pack or a successful trace is returned."""
    recorder = TraceRecorder()
    try:
        with pytest.raises(ValueError, match="INVALID_CONTEXT_CANDIDATE"):
            prepare_context(
                "What?",
                (replace(_candidate("first", "alpha"), workspace_id="another"),),
                workspace_id="workspace",
                index_generation=3,
                budget=10,
                token_counter=len,
                tokenizer_id="chars/test",
                recorder=recorder,
            )
        assert recorder.flush(timeout=1)
        event = next(event for event in recorder.snapshot() if event.stage == "context_selection")
        assert event.status == "error"
        assert event.decision and event.decision.reason == "source_identity_mismatch"
    finally:
        recorder.close(timeout=1)


def test_decision_budget_and_categories_refuse_contradictory_metadata() -> None:
    """Finite telemetry schemas cannot silently label a contradictory allowance as observed."""
    with pytest.raises(ValueError, match="INCONSISTENT_STAGE_DECISION_BUDGET"):
        StageDecision(kind="context_selection", budget=10, consumed=9, remaining=2, budget_unit="source_content")
    with pytest.raises(ValueError, match="INCONSISTENT_STAGE_DECISION_FIELDS"):
        StageDecision(kind="query_facet", input_rank=9)


def test_structured_decision_is_flattened_to_existing_otlp_metadata() -> None:
    """The optional sink receives scalar fields with no Python mapping representation or source text."""
    batches: list[list[dict[str, Any]]] = []

    class Sink:
        def send(self, spans: list[dict[str, object]]) -> None:
            batches.append(spans)

    recorder = TraceRecorder(exporter=StageOtlpExporter(sink=Sink()))
    try:
        prepare_context(
            "What is alpha?",
            (_candidate("first", "alpha"),),
            workspace_id="workspace",
            index_generation=3,
            budget=1000,
            token_counter=len,
            tokenizer_id="chars/test",
            recorder=recorder,
        )
        assert recorder.flush(timeout=1)
        attributes = [attribute for batch in batches for span in batch for attribute in span["attributes"]]
        assert any(attribute["key"] == "langfuse.observation.metadata.decision_budget" for attribute in attributes)
        assert "alpha" not in json.dumps(batches)
    finally:
        recorder.close(timeout=1)


def test_serialized_trial_cost_uses_actual_wire_and_preserves_signed_boundary_delta() -> None:
    """A nonlinear tokenizer's actual trial delta is neither source cost nor necessarily positive."""
    candidates = tuple(_candidate(str(index), "source-" + str(index)) for index in range(4))

    def counter(text: str) -> int:
        if text.startswith('{"evidence":'):
            return {1: 1000, 2: 900, 3: 2000}[len(json.loads(text)["evidence"])]
        return len(text)

    recorder = TraceRecorder()
    try:
        pack = prepare_context(
            "What is measured?",
            candidates,
            workspace_id="workspace",
            index_generation=3,
            budget=1000,
            token_counter=counter,
            tokenizer_id="nonlinear/test",
            recorder=recorder,
        )
        assert [item.chunk_id for item in pack.selected] == ["0", "1"]
        assert pack.serialized_tokens == 900
        assert [
            (item.prior_serialized_tokens, item.projected_serialized_tokens, item.serialized_token_delta)
            for item in pack.decisions
        ] == [(0, 1000, 1000), (1000, 900, -100), (900, 2000, 1100), (900, None, None)]
        assert [item.serialized_measurement for item in pack.decisions] == ["counted"] * 3 + ["not_evaluated"]
        assert recorder.flush(timeout=1)
        children = [
            event.decision
            for event in recorder.snapshot()
            if event.decision and event.decision.kind == "context_candidate"
        ]
        assert [item.serialized_token_delta for item in children] == [1000, -100, 1100, None]
        assert children[1].source_content_tokens != children[1].serialized_token_delta
    finally:
        recorder.close(timeout=1)


def test_containment_and_item_limit_never_invent_an_unmeasured_trial_wire_cost() -> None:
    """True containment links the retained occurrence; skipped branches do not run another token trial."""
    parent = _candidate("parent", "shared original")
    child = replace(parent, chunk_id="child")
    recorder = TraceRecorder()
    try:
        pack = prepare_context(
            "What is shared?",
            [parent, child],
            workspace_id="workspace",
            index_generation=3,
            budget=10000,
            token_counter=len,
            tokenizer_id="chars/test",
            policy="contained_span",
            recorder=recorder,
        )
        assert pack.decisions[1].reason == "contained_source_span"
        assert pack.decisions[1].projected_serialized_tokens is None
        assert recorder.flush(timeout=1)
        decision = next(
            event.decision
            for event in recorder.snapshot()
            if event.decision and event.decision.reason == "contained_source_span"
        )
        workspace_hash = hashlib.sha256(b"workspace").hexdigest()
        assert decision.retained_item_hash == hashlib.sha256(f"{workspace_hash}:parent".encode()).hexdigest()
        assert decision.serialized_measurement == "not_evaluated"
        limited = select_context(
            [parent, _candidate("other", "other")],
            workspace_id="workspace",
            index_generation=3,
            budget=10000,
            token_counter=len,
            tokenizer_id="chars/test",
            max_items=1,
        )
        assert limited.decisions[1].reason == "item_limit"
        assert limited.decisions[1].serialized_measurement == "not_evaluated"
        assert limited.decisions[1].serialized_token_delta is None
    finally:
        recorder.close(timeout=1)


def test_source_budget_does_not_add_serialized_trial_measurements_or_counter_calls() -> None:
    """Source-budget admission keeps its original counter calls and labels trial wire costs unavailable."""
    calls = []

    def counter(text: str) -> int:
        calls.append(text)
        return len(text)

    pack = select_context(
        [_candidate("one", "first"), _candidate("two", "second")],
        workspace_id="workspace",
        index_generation=3,
        budget=5,
        budget_unit="source_content",
        token_counter=counter,
        tokenizer_id="chars/test",
    )
    assert len(calls) == 3
    assert calls[-1] == pack.serialized_context
    assert all(item.serialized_measurement == "source_budget" for item in pack.decisions)
    assert all(item.prior_serialized_tokens is item.projected_serialized_tokens is None for item in pack.decisions)


def test_fusion_native_origins_votes_duplicates_and_output_exclusion_survive_otlp() -> None:
    """Independent query origins remain visible without creating extra RRF votes or exposing private IDs."""
    private = "private-query-source-marker"
    first, other = _candidate(private, private), _candidate("other", "other")
    query_hash = hashlib.sha256(private.encode()).hexdigest()
    dense = RetrievalSignal("dense", query_hash, 1, 0.1, "cosine_distance")
    observations = [
        (first, dense),
        (first, dense),
        (first, RetrievalSignal("dense", "b" * 64, 2, 0.2, "cosine_distance")),
        (first, RetrievalSignal("lexical", query_hash, 1, 5.0, "postgres_ts_rank_cd")),
        (other, RetrievalSignal("dense", query_hash, 2, 0.2, "cosine_distance")),
    ]
    recorder = TraceRecorder()
    batches: list[list[dict[str, Any]]] = []

    class Sink:
        def send(self, spans: list[dict[str, object]]) -> None:
            batches.append(spans)

    try:
        result = fuse_context_observations(
            observations, workspace_id="workspace", index_generation=3, max_candidates=1, recorder=recorder
        )
        assert result == fuse_ranked_candidates(
            observations, workspace_id="workspace", index_generation=3, max_candidates=1
        )
        assert recorder.flush(timeout=1)
        events = recorder.snapshot()
        children = [event for event in events if event.decision and event.decision.kind == "fusion_candidate"]
        assert len(children) == 2
        first_decision, omitted = [event.decision for event in children]
        assert first_decision and omitted and first_decision.native_signals
        assert first_decision.input_count == 4 and len(first_decision.native_signals) == 3
        assert sum(item.duplicate_count for item in first_decision.native_signals) == 1
        assert sum(bool(item.contribution) for item in first_decision.native_signals) == 2
        assert first_decision.fusion_score == pytest.approx(2 / 61)
        assert omitted.reason == "fusion_output_limit" and omitted.output_rank is None and omitted.fusion_rank == 2
        parent = next(event for event in events if event.decision and event.decision.kind == "candidate_fusion")
        assert all(event.parent_span_id == parent.span_id for event in children)
        StageOtlpExporter(sink=Sink()).export(events)
        attributes = [
            {item["key"]: item["value"] for item in span["attributes"]}
            for batch in batches
            for span in batch
            if any(item["key"].endswith("decision_native_signals") for item in span["attributes"])
        ]
        assert len(attributes) == 2
        assert all(
            item["langfuse.observation.metadata.decision_native_signal_schema"]
            == {"stringValue": "rrf-native-signals/v1"}
            for item in attributes
        )
        serialized = attributes[0]["langfuse.observation.metadata.decision_native_signals"]["stringValue"]
        assert len(json.loads(serialized)) == 3
        assert private not in json.dumps(batches) and query_hash not in json.dumps(batches)
    finally:
        recorder.close(timeout=1)


def test_maximum_fusion_signals_fit_bounded_candidate_observations_without_queue_overload() -> None:
    """Eight queries across two planes retain all 800 native signals in only fifty candidate children."""
    candidates = [_candidate(f"candidate-{rank}", f"source-{rank}") for rank in range(50)]
    observations = []
    for query in range(8):
        query_hash = hashlib.sha256(str(query).encode()).hexdigest()
        for rank, item in enumerate(candidates, start=1):
            observations.extend(
                [
                    (item, RetrievalSignal("dense", query_hash, rank, rank / 50, "cosine_distance")),
                    (item, RetrievalSignal("lexical", query_hash, rank, float(rank), "postgres_ts_rank_cd")),
                ]
            )
    recorder = TraceRecorder()
    try:
        result = fuse_context_observations(
            observations, workspace_id="workspace", index_generation=3, recorder=recorder
        )
        assert len(result) == 50 and recorder.flush(timeout=1)
        children = [
            event.decision
            for event in recorder.snapshot()
            if event.decision and event.decision.kind == "fusion_candidate"
        ]
        assert len(children) == 50
        assert sum(len(item.native_signals or ()) for item in children) == 800
        assert all(sum(bool(signal.contribution) for signal in item.native_signals or ()) == 2 for item in children)
        assert recorder.counters().dropped == 0
    finally:
        recorder.close(timeout=1)


@pytest.mark.parametrize("maximum", [0, True, 51])
def test_observed_fusion_preserves_the_owners_invalid_output_cap_rejection(maximum: int) -> None:
    """Observing excluded candidates must never bypass the caller's requested-cap validation."""
    with pytest.raises(ValueError, match="INVALID_FUSION_LIMIT"):
        fuse_context_observations([], workspace_id="workspace", index_generation=3, max_candidates=maximum)


def test_serialized_decision_rejects_a_fabricated_delta_or_skipped_measurement() -> None:
    """A signed measured delta is valid; mismatched arithmetic and invented skipped costs are not."""
    measured = StageDecision(
        kind="context_candidate",
        budget_unit="serialized_context",
        prior_serialized_tokens=20,
        projected_serialized_tokens=19,
        serialized_token_delta=-1,
        serialized_measurement="counted",
    )
    assert measured.serialized_token_delta == -1
    with pytest.raises(ValueError, match="INCONSISTENT_SERIALIZED_COST"):
        replace(measured, serialized_token_delta=1)
    with pytest.raises(ValueError, match="INCONSISTENT_SERIALIZED_COST"):
        replace(measured, serialized_measurement="not_evaluated")
