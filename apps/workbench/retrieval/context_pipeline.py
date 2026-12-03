"""Observe actual query analysis and source-preserving packing through the existing trace recorder."""

import hashlib
from collections import Counter
from collections.abc import Callable, Mapping, Sequence

from apps.workbench.observability.decisions import DecisionReason, NativeFusionSignal, StageDecision
from apps.workbench.observability.tracing import StageSpan, TraceRecorder, trace_scope, trace_stage
from apps.workbench.retrieval.context_selection import (
    BudgetUnit,
    ContextCandidate,
    ContextPack,
    ContextWireFormat,
    SelectionPolicy,
    context_provenance_digest,
    select_context,
    verify_context_wire,
)
from apps.workbench.retrieval.hybrid import (
    FusedCandidate,
    RetrievalSignal,
    _validate_fusion_limits,
    fuse_ranked_candidates,
)
from apps.workbench.retrieval.query_analysis import decompose_query
from apps.workbench.retrieval.query_language import query_language_hint

_REJECTIONS: dict[str, DecisionReason] = {
    "INVALID_CONTEXT_CANDIDATE": "source_identity_mismatch",
    "CONTEXT_SOURCE_VERSION_MISMATCH": "source_version_mismatch",
    "INVALID_CONTEXT_SCOPE": "invalid_scope",
    "CONTEXT_WIRE_SIDECAR_MISMATCH": "wire_binding_mismatch",
    "CONTEXT_NATIVE_LOCATOR_REQUIRED": "native_locator_required",
    "CONTEXT_NATIVE_LOCATOR_MISMATCH": "native_locator_mismatch",
    "INVALID_CONTEXT_TOKEN_COUNT": "invalid_token_measurement",
    "INVALID_CONTEXT_POLICY": "invalid_policy",
    "INVALID_QUERY_ANALYSIS_INPUT": "invalid_query",
    "INVALID_FUSION_SIGNAL": "invalid_fusion_signal",
    "FUSION_SOURCE_IDENTITY_MISMATCH": "source_identity_mismatch",
    "FUSION_QUERY_RANK_CONFLICT": "fusion_query_rank_conflict",
    "FUSION_QUERY_CANDIDATE_CONFLICT": "fusion_query_candidate_conflict",
    "INVALID_FUSION_LIMIT": "invalid_policy",
}


def _scoped_hash(workspace_id: str, value: str) -> str:
    workspace = hashlib.sha256(workspace_id.encode()).hexdigest()
    return hashlib.sha256(f"{workspace}:{value}".encode()).hexdigest()


def _observe_analysis(query: str, *, workspace_id: str) -> None:
    with trace_stage("query_analysis") as span:
        try:
            hints = decompose_query(query)
        except ValueError as error:
            span.decision = StageDecision(kind="query_analysis", reason=_REJECTIONS.get(str(error), "invalid_input"))
            raise
        language = query_language_hint(query)
        span.decision = StageDecision(
            kind="query_analysis",
            strategy="explicit_clauses" if len(hints) > 1 else "original_query",
            reason="clause_hints" if len(hints) > 1 else "original_preserved",
            input_count=1,
            output_count=len(hints),
            binding_hash=_scoped_hash(workspace_id, query),
            language=language,
            language_source="question_prefix" if language != "unknown" else "unavailable",
        )
        for position, hint in enumerate(hints, start=1):
            with trace_stage("query_analysis") as child:
                child.decision = StageDecision(
                    kind="query_facet",
                    item_hash=_scoped_hash(workspace_id, hint),
                    binding_hash=_scoped_hash(workspace_id, query),
                    input_rank=position,
                )


def _observe_pack(span: StageSpan, pack: ContextPack, *, workspace_id: str, policy: SelectionPolicy) -> None:
    try:
        used = pack.source_content_tokens if pack.budget_unit == "source_content" else pack.serialized_tokens
        span.set_counts(chunk_count=len(pack.selected), token_count=used, token_provenance="tokenizer_counted_proxy")
        span.decision = StageDecision(
            kind="context_selection",
            strategy=policy,
            input_count=len(pack.decisions),
            output_count=len(pack.selected),
            budget=pack.budget,
            consumed=used,
            remaining=pack.budget - used,
            budget_unit=pack.budget_unit,
            wire_format=pack.wire_format,
            binding_hash=pack.provenance_sha256,
            source_content_tokens=pack.source_content_tokens,
            serialized_context_tokens=pack.serialized_tokens,
        )
        selected_ranks = {item.chunk_id: rank for rank, item in enumerate(pack.selected, start=1)}
        for decision in pack.decisions:
            with trace_stage("context_selection") as child:
                child.decision = StageDecision(
                    kind="context_candidate",
                    reason=decision.reason,
                    input_rank=decision.rank,
                    output_rank=selected_ranks.get(decision.chunk_id),
                    item_hash=_scoped_hash(workspace_id, decision.chunk_id),
                    binding_hash=pack.provenance_sha256,
                    source_content_tokens=decision.source_content_tokens,
                    budget_unit=pack.budget_unit,
                    retained_item_hash=_scoped_hash(workspace_id, decision.retained_chunk_id)
                    if decision.retained_chunk_id is not None
                    else None,
                    prior_serialized_tokens=decision.prior_serialized_tokens,
                    projected_serialized_tokens=decision.projected_serialized_tokens,
                    serialized_token_delta=decision.serialized_token_delta,
                    serialized_measurement=decision.serialized_measurement,
                )
    except Exception:
        # Observer failures cannot change an authorized pack or replace its functional error.
        span.decision = StageDecision(kind="context_selection", reason="diagnostic_unavailable")


def prepare_context(
    query: str,
    candidates: Sequence[ContextCandidate],
    *,
    workspace_id: str,
    index_generation: int,
    budget: int,
    token_counter: Callable[[str], int],
    tokenizer_id: str,
    policy: SelectionPolicy = "ranked_prefix",
    budget_unit: BudgetUnit = "serialized_context",
    max_items: int = 10,
    wire_format: ContextWireFormat = "full_provenance",
    native_locators: Mapping[str, Mapping[str, object]] | None = None,
    recorder: TraceRecorder | None = None,
) -> ContextPack:
    """
    Execute the existing packer and verify native provenance before observing its actual decisions.

    :param query: Original question; clause/language hints are diagnostic and never establish sufficient evidence.
    :param candidates: Caller-authorized source occurrences, in the actual selected retrieval order.
    :param workspace_id: Required authorized workspace scope.
    :param index_generation: Required immutable generation.
    :param budget: Positive context budget in the declared unit.
    :param token_counter: Deterministic local counter reused by the owning packer.
    :param tokenizer_id: Explicit versioned counter identity.
    :param policy: Existing packing policy; defaults to ranked prefix.
    :param budget_unit: Actual serialized context by default.
    :param max_items: Existing selected-item cap, ten by default.
    :param wire_format: Original full provenance by default, or explicit compact citations.
    :param native_locators: Full selected native PDF metadata, separately verified by its qualified source owner.
    :param recorder: Existing optional recorder; observation overload/failure cannot alter the pack.
    :returns: The byte-identical result of the existing pure packer, with verified wire/sidecar binding.
    :raises ValueError: If the query, source scope, budget, native locator or pack binding is invalid.
    """
    with trace_scope(recorder=recorder, workspace_id=workspace_id, index_generation=index_generation):
        _observe_analysis(query, workspace_id=workspace_id)
        with trace_stage("context_selection") as span:
            try:
                pack = select_context(
                    candidates,
                    workspace_id=workspace_id,
                    index_generation=index_generation,
                    budget=budget,
                    token_counter=token_counter,
                    tokenizer_id=tokenizer_id,
                    policy=policy,
                    budget_unit=budget_unit,
                    max_items=max_items,
                    wire_format=wire_format,
                )
                verify_context_wire(
                    pack, workspace_id=workspace_id, index_generation=index_generation, native_locators=native_locators
                )
            except ValueError as error:
                span.decision = StageDecision(
                    kind="context_selection", reason=_REJECTIONS.get(str(error), "invalid_input")
                )
                raise
            _observe_pack(span, pack, workspace_id=workspace_id, policy=policy)
        return pack


def _native_signals(
    item: FusedCandidate, counts: Counter[tuple[str, RetrievalSignal]], *, workspace_id: str
) -> tuple[NativeFusionSignal, ...]:
    contributions = dict(item.plane_contributions)
    winners = {
        plane: min(
            (signal for signal in item.signals if signal.plane == plane),
            key=lambda signal: (signal.rank, signal.query_hash, signal.score),
        )
        for plane in contributions
    }
    return tuple(
        NativeFusionSignal(
            plane=signal.plane,
            query_hash=_scoped_hash(workspace_id, signal.query_hash),
            rank=signal.rank,
            score=signal.score,
            score_type=signal.score_type,
            contribution=contributions[signal.plane] if winners[signal.plane] == signal else 0.0,
            duplicate_count=counts[item.candidate.chunk_id, signal] - 1,
        )
        for signal in item.signals
    )


def _observe_fusion(
    span: StageSpan,
    fused: tuple[FusedCandidate, ...],
    observations: Sequence[tuple[ContextCandidate, RetrievalSignal]],
    *,
    workspace_id: str,
    max_candidates: int,
    rank_constant: int,
) -> None:
    try:
        counts = Counter((item.chunk_id, signal) for item, signal in observations)
        span.decision = StageDecision(
            kind="candidate_fusion",
            strategy="best_rank_per_plane_rrf",
            reason="deduplicated_native_signals",
            input_count=len(observations),
            output_count=min(len(fused), max_candidates),
        )
        for item in fused:
            retained = item.fusion_rank <= max_candidates
            with trace_stage("candidate_fusion") as child:
                child.decision = StageDecision(
                    kind="fusion_candidate",
                    strategy="best_rank_per_plane_rrf",
                    reason="fused_candidate" if retained else "fusion_output_limit",
                    item_hash=_scoped_hash(workspace_id, item.candidate.chunk_id),
                    binding_hash=context_provenance_digest((item.candidate,)),
                    output_rank=item.fusion_rank if retained else None,
                    input_count=sum(counts[item.candidate.chunk_id, signal] for signal in item.signals),
                    output_count=int(retained),
                    native_signals=_native_signals(item, counts, workspace_id=workspace_id),
                    rank_constant=rank_constant,
                    fusion_score=item.fusion_score,
                    fusion_rank=item.fusion_rank,
                )
    except Exception:
        span.decision = StageDecision(kind="candidate_fusion", reason="diagnostic_unavailable")


def fuse_context_observations(
    observations: Sequence[tuple[ContextCandidate, RetrievalSignal]],
    *,
    workspace_id: str,
    index_generation: int,
    max_candidates: int = 50,
    rank_constant: int = 60,
    recorder: TraceRecorder | None = None,
) -> tuple[FusedCandidate, ...]:
    """
    Observe the existing bounded fusion owner without changing native signals or source validation.

    :param observations: Authorized occurrence/native query-signal pairs, as required by the fusion owner.
    :param workspace_id: Required authorized workspace.
    :param index_generation: Required immutable generation.
    :param max_candidates: Maximum output occurrences, at most fifty.
    :param rank_constant: Existing RRF denominator constant; defaults to sixty.
    :param recorder: Existing optional bounded trace recorder.
    :returns: The unchanged fusion result with actual deduplication counts observed.
    :raises ValueError: If the owning fusion function rejects source, scope, score or rank evidence.
    """
    with trace_stage(
        "candidate_fusion", recorder=recorder, workspace_id=workspace_id, index_generation=index_generation
    ) as span:
        try:
            _validate_fusion_limits(
                max_candidates=max_candidates, rank_constant=rank_constant, observation_count=len(observations)
            )
            fused = fuse_ranked_candidates(
                observations,
                workspace_id=workspace_id,
                index_generation=index_generation,
                max_candidates=50,
                rank_constant=rank_constant,
            )
        except ValueError as error:
            span.decision = StageDecision(kind="candidate_fusion", reason=_REJECTIONS.get(str(error), "invalid_input"))
            raise
        _observe_fusion(
            span,
            fused,
            observations,
            workspace_id=workspace_id,
            max_candidates=max_candidates,
            rank_constant=rank_constant,
        )
        return fused[:max_candidates]
