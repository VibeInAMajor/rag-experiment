"""Bounded, source-preserving rank fusion adapted from Enterprise's retrieval signals."""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from math import isfinite
from typing import Literal

from apps.workbench.retrieval.context_selection import ContextCandidate, _validate_candidates

_SHA256 = re.compile(r"[a-f0-9]{64}")
_MAX_SIGNALS = 800


@dataclass(frozen=True)
class RetrievalSignal:
    """One original retriever/query rank and native score, distinct from the fusion score."""

    plane: Literal["dense", "lexical"]
    query_hash: str
    rank: int
    score: float
    score_type: Literal["cosine_distance", "postgres_ts_rank_cd"]


@dataclass(frozen=True)
class FusedCandidate:
    """Unchanged authorized occurrence and all retained query-local retrieval evidence."""

    candidate: ContextCandidate
    signals: tuple[RetrievalSignal, ...]
    fusion_score: float
    fusion_rank: int
    plane_contributions: tuple[tuple[str, float], ...] = ()


def _validate_fusion_limits(*, max_candidates: int, rank_constant: int, observation_count: int) -> None:
    if (
        type(max_candidates) is not int
        or not 1 <= max_candidates <= 50
        or type(rank_constant) is not int
        or not 1 <= rank_constant <= 1000
        or observation_count > _MAX_SIGNALS
    ):
        raise ValueError("INVALID_FUSION_LIMIT")


def fuse_ranked_candidates(
    observations: Sequence[tuple[ContextCandidate, RetrievalSignal]],
    *,
    workspace_id: str,
    index_generation: int,
    max_candidates: int = 50,
    rank_constant: int = 60,
) -> tuple[FusedCandidate, ...]:
    """
    Fuse at most fifty distinct source occurrences using the best rank contributed by each plane.

    :param observations: At most 800 query-local signals over at most 50 unique, unchanged candidates.
    :param workspace_id: Required caller-authorized workspace for every occurrence.
    :param index_generation: Required immutable generation for every occurrence.
    :param max_candidates: Explicit output cap between one and fifty.
    :param rank_constant: RRF denominator constant between one and 1,000; defaults to 60.
    :returns: Deterministic score-descending, chunk-ID-ascending occurrences with original signal provenance.
    :raises ValueError: If limits, scope, source integrity, native scores or query-local ranks conflict.
    """
    _validate_fusion_limits(
        max_candidates=max_candidates, rank_constant=rank_constant, observation_count=len(observations)
    )
    candidates: dict[str, ContextCandidate] = {}
    signals: dict[str, set[RetrievalSignal]] = {}
    ranks: dict[tuple[str, str, int], str] = {}
    local_candidates: dict[tuple[str, str, str], RetrievalSignal] = {}
    for candidate, signal in observations:
        if (
            signal.plane not in {"dense", "lexical"}
            or not isinstance(signal.query_hash, str)
            or _SHA256.fullmatch(signal.query_hash) is None
            or type(signal.rank) is not int
            or not 1 <= signal.rank <= 50
            or type(signal.score) not in {int, float}
            or not isfinite(signal.score)
            or signal.score < 0
            or signal.score_type != ("cosine_distance" if signal.plane == "dense" else "postgres_ts_rank_cd")
            or signal.plane == "dense"
            and signal.score > 2
        ):
            raise ValueError("INVALID_FUSION_SIGNAL")
        if candidates.setdefault(candidate.chunk_id, candidate) != candidate:
            raise ValueError("FUSION_SOURCE_IDENTITY_MISMATCH")
        local_rank = signal.plane, signal.query_hash, signal.rank
        if ranks.setdefault(local_rank, candidate.chunk_id) != candidate.chunk_id:
            raise ValueError("FUSION_QUERY_RANK_CONFLICT")
        local_candidate = signal.plane, signal.query_hash, candidate.chunk_id
        if local_candidates.setdefault(local_candidate, signal) != signal:
            raise ValueError("FUSION_QUERY_CANDIDATE_CONFLICT")
        signals.setdefault(candidate.chunk_id, set()).add(signal)
    _validate_candidates(tuple(candidates.values()), workspace_id=workspace_id, index_generation=index_generation)
    scored: list[tuple[ContextCandidate, tuple[RetrievalSignal, ...], float, tuple[tuple[str, float], ...]]] = []
    for identifier, candidate in candidates.items():
        local = tuple(
            sorted(signals[identifier], key=lambda value: (value.plane, value.query_hash, value.rank, value.score))
        )
        best: dict[str, int] = {}
        for signal in local:
            best[signal.plane] = min(best.get(signal.plane, signal.rank), signal.rank)
        contributions = tuple((plane, 1 / (rank_constant + best[plane])) for plane in sorted(best))
        score = sum(value for _, value in contributions)
        scored.append((candidate, local, score, contributions))
    scored.sort(key=lambda value: (-value[2], value[0].chunk_id))
    return tuple(
        FusedCandidate(
            candidate=item, signals=local, fusion_score=score, fusion_rank=rank, plane_contributions=contributions
        )
        for rank, (item, local, score, contributions) in enumerate(scored[:max_candidates], start=1)
    )
