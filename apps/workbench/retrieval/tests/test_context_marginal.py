"""Source-neutral marginal query participation and immutable-context regressions."""

import hashlib
from dataclasses import replace

import pytest

from apps.workbench.retrieval.context_marginal import rank_marginal_context
from apps.workbench.retrieval.context_selection import ContextCandidate, select_context


def _candidate(identifier: str, text: str, *, start: int = 0, source: str = "source") -> ContextCandidate:
    return ContextCandidate(
        chunk_id=identifier,
        workspace_id="workspace",
        index_generation=3,
        source_id=source,
        source_version_id="version",
        original_source_id=source,
        original_sha256="a" * 64,
        char_start=start,
        char_end=start + len(text),
        content_sha256=hashlib.sha256(text.encode()).hexdigest(),
        content=text,
    )


def test_explicit_second_aspect_can_precede_repeated_first_aspect() -> None:
    """Reward a missing query clause while keeping the strongest original occurrence first."""
    candidates = (_candidate("anchor", "alpha"), _candidate("repeat", "alpha"), _candidate("new", "delta"))
    result = rank_marginal_context(
        "alpha; delta", candidates, workspace_id="workspace", index_generation=3, relevance_weight=0.5
    )
    assert result.ordered == (candidates[0], candidates[2], candidates[1])
    assert [(row.original_rank, row.proposed_rank) for row in result.decisions] == [(1, 1), (3, 2), (2, 3)]
    assert result.decisions[1].reason == "marginal_query_coverage"
    assert len(result.facet_hashes) == 2
    assert all(len(value) == 64 for value in result.facet_hashes)


def test_rank_control_and_absent_query_signal_preserve_original_order() -> None:
    """Unsupported lexical hints or an explicitly rank-only weight do not fabricate a reordering."""
    candidates = (_candidate("first", "alpha"), _candidate("second", "alpha"), _candidate("third", "delta"))
    for query, weight in (("alpha; delta", 1.0), ("невідомі відомості", 0.5)):
        result = rank_marginal_context(
            query, candidates, workspace_id="workspace", index_generation=3, relevance_weight=weight
        )
        assert result.ordered == candidates
        assert all(row.reason == "rank_fallback" for row in result.decisions[1:])


def test_same_occurrence_overlap_requires_matching_text_and_source_version() -> None:
    """A shared interval number cannot suppress another source or a mismatching text occurrence."""
    anchor = _candidate("anchor", "alpha delta")
    overlapping = _candidate("overlap", "delta", start=6)
    mismatch = _candidate("mismatch", "gamma", start=6)
    other_source = _candidate("other", "delta", start=6, source="other-source")
    result = rank_marginal_context(
        "alpha delta gamma", (anchor, overlapping, mismatch, other_source), workspace_id="workspace", index_generation=3
    )
    shares = {row.chunk_id: row.source_overlap_share for row in result.decisions}
    assert shares["overlap"] == 1.0
    assert shares["mismatch"] == 0.0
    assert shares["other"] == 0.0


def test_unaligned_source_offsets_do_not_invent_textual_redundancy() -> None:
    """Parser-normalized text with different original span length keeps its unknown overlap unsuppressed."""
    candidates = (_candidate("anchor", "alpha"), replace(_candidate("other", "alpha"), char_end=12))
    result = rank_marginal_context("alpha", candidates, workspace_id="workspace", index_generation=3)
    assert result.decisions[1].source_overlap_share == 0.0


def test_distinct_pdf_coordinate_proofs_do_not_establish_overlap() -> None:
    """Equal projection offsets cannot silently subsume another native page/block occurrence."""
    first = replace(
        _candidate("first", "alpha"), source_span_basis="extracted_pdf_projection", native_locator_sha256="a" * 64
    )
    second = replace(first, chunk_id="second", native_locator_sha256="b" * 64)
    result = rank_marginal_context("alpha", (first, second), workspace_id="workspace", index_generation=3)
    assert result.decisions[1].source_overlap_share == 0.0


def test_reordered_candidates_use_the_same_exact_serialized_budget_owner() -> None:
    """Ranking changes no text or locator and cannot bypass the whole-payload token budget."""
    candidates = (_candidate("first", "alpha"), _candidate("second", "alpha"), _candidate("third", "delta"))
    ranking = rank_marginal_context(
        "alpha; delta", candidates, workspace_id="workspace", index_generation=3, relevance_weight=0.5
    )
    pack = select_context(
        ranking.ordered,
        workspace_id="workspace",
        index_generation=3,
        budget=1200,
        token_counter=len,
        tokenizer_id="unicode-codepoints/test-v1",
    )
    assert pack.serialized_tokens <= 1200
    assert pack.selected == ranking.ordered[: len(pack.selected)]
    assert all(any(item is original for original in candidates) for item in pack.selected)


@pytest.mark.parametrize("weight", [-0.1, 1.1, True, float("nan"), float("inf")])
def test_invalid_weights_do_not_reach_context_selection(weight: float) -> None:
    """Refuse non-finite or out-of-contract utility configuration."""
    with pytest.raises(ValueError, match="INVALID_MARGINAL_RELEVANCE_WEIGHT"):
        rank_marginal_context("alpha", (), workspace_id="workspace", index_generation=3, relevance_weight=weight)


def test_cross_workspace_and_generation_candidates_are_rejected() -> None:
    """The ranking entry point preserves the owning occurrence validator's scope fences."""
    original = _candidate("first", "alpha")
    for candidate in (replace(original, workspace_id="other"), replace(original, index_generation=4)):
        with pytest.raises(ValueError, match="INVALID_CONTEXT_CANDIDATE"):
            rank_marginal_context("alpha", (candidate,), workspace_id="workspace", index_generation=3)


def test_empty_pool_is_an_empty_ranking_without_sufficiency_claim() -> None:
    """A valid query with no candidates yields no fabricated evidence."""
    result = rank_marginal_context("alpha", (), workspace_id="workspace", index_generation=3)
    assert result.ordered == result.decisions == ()
