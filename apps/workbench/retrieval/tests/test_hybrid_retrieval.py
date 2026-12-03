"""Pinned Enterprise RRF provenance, independent-query and source-conflict regressions."""

from dataclasses import replace
from hashlib import sha256
from typing import Literal

import pytest

from apps.workbench.retrieval.context_selection import ContextCandidate
from apps.workbench.retrieval.hybrid import RetrievalSignal, fuse_ranked_candidates


def _candidate(identifier: str) -> ContextCandidate:
    return ContextCandidate(
        chunk_id=identifier,
        workspace_id="workspace",
        index_generation=3,
        source_id=identifier,
        source_version_id="version",
        original_source_id=identifier,
        original_sha256="a" * 64,
        char_start=0,
        char_end=len(identifier),
        content_sha256=sha256(identifier.encode()).hexdigest(),
        content=identifier,
    )


def _signal(plane: Literal["dense", "lexical"], rank: int, *, query: str = "a", score: float = 0.5) -> RetrievalSignal:
    return RetrievalSignal(
        plane=plane,
        query_hash=query * 64,
        rank=rank,
        score=score,
        score_type="cosine_distance" if plane == "dense" else "postgres_ts_rank_cd",
    )


def test_multiplane_multiquery_ranks_survive_order_reversal_without_manufacturing_votes() -> None:
    """Repeated independent queries preserve evidence while the best rank per plane remains authoritative."""
    shared, other = _candidate("shared"), _candidate("other")
    observations = [
        (shared, _signal("dense", 1)),
        (shared, _signal("dense", 2, query="b")),
        (shared, _signal("lexical", 1)),
        (other, _signal("dense", 2)),
    ]
    forward = fuse_ranked_candidates(observations, workspace_id="workspace", index_generation=3)
    assert forward == fuse_ranked_candidates(list(reversed(observations)), workspace_id="workspace", index_generation=3)
    assert forward[0].candidate is shared and len(forward[0].signals) == 3
    assert forward[0].fusion_score == pytest.approx(2 / 61)
    assert forward[1].fusion_score == pytest.approx(1 / 62)


def test_native_scores_are_not_mixed_and_ties_are_deterministic() -> None:
    """A larger native score cannot create a stronger rank vote or alter a chunk-ID tie."""
    left, right = _candidate("a"), _candidate("b")
    observations = [(right, _signal("dense", 1)), (left, _signal("lexical", 1, score=999.0))]
    fused = fuse_ranked_candidates(observations, workspace_id="workspace", index_generation=3)
    assert [item.candidate.chunk_id for item in fused] == ["a", "b"]
    assert fused[0].fusion_score == fused[1].fusion_score
    assert fused[0].signals[0].score == 999.0


def test_foreign_source_identity_cannot_be_hidden_by_another_query() -> None:
    """An identical ID with changed canonical source bytes is rejected before fusion."""
    item = _candidate("one")
    changed = replace(item, source_version_id="other-version")
    with pytest.raises(ValueError, match="^FUSION_SOURCE_IDENTITY_MISMATCH$"):
        fuse_ranked_candidates(
            [(item, _signal("dense", 1)), (changed, _signal("lexical", 1))],
            workspace_id="workspace",
            index_generation=3,
        )


def test_cross_workspace_and_query_rank_conflicts_fail_closed() -> None:
    """The existing provenance validator and query-local rank checks remain separate mandatory gates."""
    item = _candidate("one")
    with pytest.raises(ValueError, match="INVALID_CONTEXT_CANDIDATE"):
        fuse_ranked_candidates([(item, _signal("dense", 1))], workspace_id="other", index_generation=3)
    with pytest.raises(ValueError, match="FUSION_QUERY_RANK_CONFLICT"):
        fuse_ranked_candidates(
            [(item, _signal("dense", 1)), (_candidate("two"), _signal("dense", 1))],
            workspace_id="workspace",
            index_generation=3,
        )


@pytest.mark.parametrize(
    "signal",
    [
        replace(_signal("dense", 1), score=float("nan")),
        replace(_signal("dense", 1), score=2.1),
        replace(_signal("dense", 1), score_type="postgres_ts_rank_cd"),
        replace(_signal("lexical", 1), rank=True),
    ],
)
def test_invalid_native_signals_are_rejected_without_source_text(signal: RetrievalSignal) -> None:
    """Nonfinite scores, wrong mechanisms and malformed ranks cannot become valid provenance."""
    with pytest.raises(ValueError, match="^INVALID_FUSION_SIGNAL$"):
        fuse_ranked_candidates([(_candidate("private"), signal)], workspace_id="workspace", index_generation=3)


def test_empty_fusion_and_output_cap_are_explicit() -> None:
    """Missing evidence remains empty, and result bounds do not alter input occurrences."""
    assert fuse_ranked_candidates([], workspace_id="workspace", index_generation=3) == ()
    observations = [(_candidate(str(rank)), _signal("dense", rank)) for rank in range(1, 4)]
    assert (
        len(fuse_ranked_candidates(observations, workspace_id="workspace", index_generation=3, max_candidates=1)) == 1
    )
    with pytest.raises(ValueError, match="INVALID_FUSION_LIMIT"):
        fuse_ranked_candidates(observations, workspace_id="workspace", index_generation=3, rank_constant=True)


@pytest.mark.parametrize("changed", [replace(_signal("dense", 1), rank=2), replace(_signal("dense", 1), score=0.4)])
def test_one_query_cannot_offer_conflicting_ranks_or_scores_for_the_same_candidate(changed: RetrievalSignal) -> None:
    """Query-local duplicates are idempotent only when their complete signal agrees."""
    item = _candidate("same")
    with pytest.raises(ValueError, match="FUSION_QUERY_CANDIDATE_CONFLICT"):
        fuse_ranked_candidates(
            [(item, _signal("dense", 1)), (item, changed)], workspace_id="workspace", index_generation=3
        )
