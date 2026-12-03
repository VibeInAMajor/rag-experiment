"""Finite, source-free decisions for actually executed query and context stages."""

import re
from dataclasses import dataclass
from math import isclose, isfinite
from typing import Literal, get_args

DecisionKind = Literal[
    "query_analysis", "query_facet", "context_selection", "context_candidate", "candidate_fusion", "fusion_candidate"
]
DecisionStrategy = Literal[
    "original_query", "explicit_clauses", "ranked_prefix", "skip_oversized", "contained_span", "best_rank_per_plane_rrf"
]
DecisionReason = Literal[
    "original_preserved",
    "clause_hints",
    "selected",
    "budget_exceeded",
    "prefix_stopped",
    "item_limit",
    "contained_source_span",
    "deduplicated_native_signals",
    "invalid_input",
    "diagnostic_unavailable",
    "source_identity_mismatch",
    "source_version_mismatch",
    "invalid_scope",
    "wire_binding_mismatch",
    "native_locator_required",
    "native_locator_mismatch",
    "invalid_token_measurement",
    "invalid_policy",
    "invalid_query",
    "invalid_fusion_signal",
    "fusion_query_rank_conflict",
    "fusion_query_candidate_conflict",
    "fused_candidate",
    "fusion_output_limit",
]
_HASH = re.compile(r"[a-f0-9]{64}")
_MAX_COUNT = 2**53 - 1


@dataclass(frozen=True)
class NativeFusionSignal:
    """One scoped native observation; zero contribution preserves a non-voting query origin."""

    plane: Literal["dense", "lexical"]
    query_hash: str
    rank: int
    score: float
    score_type: Literal["cosine_distance", "postgres_ts_rank_cd"]
    contribution: float
    duplicate_count: int = 0

    def __post_init__(self) -> None:
        if (
            self.plane not in {"dense", "lexical"}
            or not isinstance(self.query_hash, str)
            or _HASH.fullmatch(self.query_hash) is None
            or type(self.rank) is not int
            or not 1 <= self.rank <= 50
            or type(self.score) not in {int, float}
            or not isfinite(self.score)
            or self.score < 0
            or self.score_type != ("cosine_distance" if self.plane == "dense" else "postgres_ts_rank_cd")
            or self.plane == "dense"
            and self.score > 2
            or type(self.contribution) not in {int, float}
            or not isfinite(self.contribution)
            or not 0 <= self.contribution <= 0.5
            or type(self.duplicate_count) is not int
            or not 0 <= self.duplicate_count < 800
        ):
            raise ValueError("INVALID_NATIVE_FUSION_DIAGNOSTIC")


@dataclass(frozen=True)
class StageDecision:
    """Only bounded categories, hashes and counts may cross the operational trace boundary."""

    kind: DecisionKind
    strategy: DecisionStrategy | None = None
    reason: DecisionReason | None = None
    item_hash: str | None = None
    binding_hash: str | None = None
    input_rank: int | None = None
    output_rank: int | None = None
    input_count: int | None = None
    output_count: int | None = None
    budget: int | None = None
    consumed: int | None = None
    remaining: int | None = None
    budget_unit: Literal["source_content", "serialized_context"] | None = None
    wire_format: Literal["full_provenance", "compact_citations"] | None = None
    source_content_tokens: int | None = None
    serialized_context_tokens: int | None = None
    language: Literal["en", "ru", "uk", "unknown"] | None = None
    language_source: Literal["question_prefix", "unavailable"] | None = None
    retained_item_hash: str | None = None
    prior_serialized_tokens: int | None = None
    projected_serialized_tokens: int | None = None
    serialized_token_delta: int | None = None
    serialized_measurement: Literal["counted", "not_evaluated", "source_budget"] | None = None
    native_signals: tuple[NativeFusionSignal, ...] | None = None
    rank_constant: int | None = None
    fusion_score: float | None = None
    fusion_rank: int | None = None

    @property
    def stage(self) -> Literal["query_analysis", "context_selection", "candidate_fusion"]:
        """Return the actual finite stage owning this observation."""
        if self.kind in {"query_analysis", "query_facet"}:
            return "query_analysis"
        if self.kind in {"context_selection", "context_candidate"}:
            return "context_selection"
        return "candidate_fusion"

    def __post_init__(self) -> None:
        if (
            self.kind not in get_args(DecisionKind)
            or self.strategy is not None
            and self.strategy not in get_args(DecisionStrategy)
            or self.reason is not None
            and self.reason not in get_args(DecisionReason)
            or self.budget_unit not in {None, "source_content", "serialized_context"}
            or self.wire_format not in {None, "full_provenance", "compact_citations"}
            or self.language not in {None, "en", "ru", "uk", "unknown"}
            or self.language_source not in {None, "question_prefix", "unavailable"}
        ):
            raise ValueError("INVALID_STAGE_DECISION_CATEGORY")
        for digest in (self.item_hash, self.binding_hash, self.retained_item_hash):
            if digest is not None and (not isinstance(digest, str) or _HASH.fullmatch(digest) is None):
                raise ValueError("INVALID_STAGE_DECISION_HASH")
        for value in (
            self.input_count,
            self.output_count,
            self.budget,
            self.consumed,
            self.remaining,
            self.source_content_tokens,
            self.serialized_context_tokens,
            self.prior_serialized_tokens,
            self.projected_serialized_tokens,
        ):
            if value is not None and (type(value) is not int or not 0 <= value <= _MAX_COUNT):
                raise ValueError("INVALID_STAGE_DECISION_COUNT")
        for rank in (self.input_rank, self.output_rank, self.fusion_rank):
            if rank is not None and (type(rank) is not int or not 1 <= rank <= 50):
                raise ValueError("INVALID_STAGE_DECISION_RANK")
        if self.budget is None and (self.consumed is not None or self.remaining is not None):
            raise ValueError("INCONSISTENT_STAGE_DECISION_BUDGET")
        if self.budget is not None and (
            self.consumed is None
            or self.remaining is None
            or self.budget_unit is None
            or self.budget != self.consumed + self.remaining
        ):
            raise ValueError("INCONSISTENT_STAGE_DECISION_BUDGET")
        if (
            self.budget is not None
            and self.kind != "context_selection"
            or self.language is not None
            and self.kind != "query_analysis"
            or self.language_source is not None
            and self.language is None
            or self.input_rank is not None
            and self.kind not in {"query_facet", "context_candidate"}
            or self.output_rank is not None
            and self.kind not in {"context_candidate", "fusion_candidate"}
            or self.kind == "query_facet"
            and self.input_rank is not None
            and self.input_rank > 8
        ):
            raise ValueError("INCONSISTENT_STAGE_DECISION_FIELDS")
        self._validate_serialized_cost()
        self._validate_fusion()

    def _validate_serialized_cost(self) -> None:
        fields = (self.prior_serialized_tokens, self.projected_serialized_tokens, self.serialized_token_delta)
        if self.serialized_measurement is None:
            if any(value is not None for value in fields):
                raise ValueError("INCONSISTENT_SERIALIZED_COST")
        elif self.kind != "context_candidate" or self.serialized_measurement not in {
            "counted",
            "not_evaluated",
            "source_budget",
        }:
            raise ValueError("INCONSISTENT_SERIALIZED_COST")
        elif self.serialized_measurement == "counted":
            prior, projected, delta = fields
            if (
                self.budget_unit != "serialized_context"
                or prior is None
                or projected is None
                or type(delta) is not int
                or abs(delta) > _MAX_COUNT
                or projected - prior != delta
            ):
                raise ValueError("INCONSISTENT_SERIALIZED_COST")
        elif self.serialized_measurement == "not_evaluated":
            if (
                self.budget_unit != "serialized_context"
                or fields[0] is None
                or any(value is not None for value in fields[1:])
            ):
                raise ValueError("INCONSISTENT_SERIALIZED_COST")
        elif self.budget_unit != "source_content" or any(value is not None for value in fields):
            raise ValueError("INCONSISTENT_SERIALIZED_COST")
        if self.retained_item_hash is not None and (
            self.kind != "context_candidate" or self.reason != "contained_source_span"
        ):
            raise ValueError("INCONSISTENT_RETAINED_EVIDENCE")

    def _validate_fusion(self) -> None:
        if self.kind != "fusion_candidate":
            if any(
                value is not None
                for value in (self.native_signals, self.rank_constant, self.fusion_score, self.fusion_rank)
            ):
                raise ValueError("INCONSISTENT_FUSION_DIAGNOSTIC")
            return
        if (
            not isinstance(self.native_signals, tuple)
            or not 1 <= len(self.native_signals) <= 800
            or any(not isinstance(item, NativeFusionSignal) for item in self.native_signals)
            or type(self.rank_constant) is not int
            or not 1 <= self.rank_constant <= 1000
            or self.fusion_score is None
            or type(self.fusion_score) not in {int, float}
            or not isfinite(self.fusion_score)
            or self.fusion_rank is None
        ):
            raise ValueError("INCONSISTENT_FUSION_DIAGNOSTIC")
        votes: set[str] = set()
        best = {
            plane: min(item.rank for item in self.native_signals if item.plane == plane)
            for plane in {item.plane for item in self.native_signals}
        }
        for item in self.native_signals:
            if item.contribution:
                if (
                    item.plane in votes
                    or item.rank != best[item.plane]
                    or not isclose(item.contribution, 1 / (self.rank_constant + item.rank))
                ):
                    raise ValueError("INCONSISTENT_FUSION_DIAGNOSTIC")
                votes.add(item.plane)
        observation_count = sum(item.duplicate_count + 1 for item in self.native_signals)
        if (
            votes != best.keys()
            or observation_count > 800
            or self.input_count is not None
            and observation_count != self.input_count
            or not isclose(self.fusion_score, sum(item.contribution for item in self.native_signals))
        ):
            raise ValueError("INCONSISTENT_FUSION_DIAGNOSTIC")
