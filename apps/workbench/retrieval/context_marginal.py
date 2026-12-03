"""Query-term marginal coverage over an authorized pool; never a semantic sufficiency judgment."""

import hashlib
import math
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from apps.workbench.retrieval.context_selection import ContextCandidate, _validate_candidates
from apps.workbench.retrieval.query_analysis import decompose_query

_WORD = re.compile(r"[^\W_]+(?:[-'][^\W_]+)*", re.UNICODE)


@dataclass(frozen=True)
class MarginalDecision:
    """Original and proposed order with bounded, non-semantic novelty diagnostics."""

    chunk_id: str
    original_rank: int
    proposed_rank: int
    utility: float
    query_term_gain: float
    source_overlap_share: float
    reason: Literal["retained_rank_anchor", "marginal_query_coverage", "rank_fallback"]


@dataclass(frozen=True)
class MarginalRanking:
    """Unmodified source occurrences; policy and clause hashes make ordering reproducible."""

    ordered: tuple[ContextCandidate, ...]
    decisions: tuple[MarginalDecision, ...]
    facet_hashes: tuple[str, ...]
    relevance_weight: float
    policy_revision: str = "query-marginal/v1"


def _terms(text: str) -> frozenset[str]:
    return frozenset(match[0].casefold() for match in _WORD.finditer(text))


def _observed_terms(text: str, query_terms: frozenset[str]) -> frozenset[str]:
    return frozenset(term for match in _WORD.finditer(text) if (term := match[0].casefold()) in query_terms)


def _overlap_share(candidate: ContextCandidate, selected: Sequence[ContextCandidate]) -> float:
    # Intervals alone do not prove aligned text after parsing; unknown alignment stays unsuppressed.
    length = candidate.char_end - candidate.char_start
    if len(candidate.content) != length:
        return 0.0
    identity = candidate.source_id, candidate.source_version_id, candidate.original_source_id, candidate.original_sha256
    ranges = []
    for prior in selected:
        if (
            (prior.source_id, prior.source_version_id, prior.original_source_id, prior.original_sha256) != identity
            or (candidate.source_span_basis or "original_text") != (prior.source_span_basis or "original_text")
            or candidate.native_locator_sha256 != prior.native_locator_sha256
            or len(prior.content) != prior.char_end - prior.char_start
        ):
            continue
        start, end = max(candidate.char_start, prior.char_start), min(candidate.char_end, prior.char_end)
        if start < end and (
            candidate.content[start - candidate.char_start : end - candidate.char_start]
            == prior.content[start - prior.char_start : end - prior.char_start]
        ):
            ranges.append((start, end))
    covered, cursor = 0, candidate.char_start
    for start, end in sorted(ranges):
        covered += max(0, end - max(start, cursor))
        cursor = max(cursor, end)
    return covered / length


def rank_marginal_context(
    query: str,
    candidates: Sequence[ContextCandidate],
    *,
    workspace_id: str,
    index_generation: int,
    relevance_weight: float = 0.8,
) -> MarginalRanking:
    """
    Balance original relevance order against new query terms in explicit question clauses.

    :param query: Original untrusted question; the bounded query-analysis contract applies.
    :param candidates: At most 50 caller-authorized occurrences with original content and locators.
    :param workspace_id: Required workspace identity, checked independently of the caller's authorization.
    :param index_generation: Required immutable generation shared by every candidate.
    :param relevance_weight: Finite original-rank weight between zero and one; defaults to 0.8.
    :returns: A permutation of unchanged occurrences and explicit original/proposed rank diagnostics.
    :raises ValueError: If query, scope, source provenance or the ranking weight is invalid.
    """
    hints = decompose_query(query)
    _validate_candidates(candidates, workspace_id=workspace_id, index_generation=index_generation)
    if (
        type(relevance_weight) not in {int, float}
        or not math.isfinite(relevance_weight)
        or not 0 <= relevance_weight <= 1
    ):
        raise ValueError("INVALID_MARGINAL_RELEVANCE_WEIGHT")
    facets = hints[1:] if len(hints) > 1 else hints
    query_terms = _terms(query)
    features = tuple(_observed_terms(candidate.content, query_terms) for candidate in candidates)
    frequencies = Counter(term for values in features for term in values)
    weights = {term: 1 + math.log((len(candidates) + 1) / (count + 1)) for term, count in frequencies.items()}
    facet_terms = tuple(_terms(facet) & weights.keys() for facet in facets)
    denominators = tuple(sum(weights[term] for term in sorted(terms)) for terms in facet_terms)
    covered: set[str] = set()
    remaining = list(range(len(candidates)))
    selected: list[ContextCandidate] = []
    decisions: list[MarginalDecision] = []
    while remaining:
        scores = []
        for index in remaining:
            gains = [
                sum(weights[term] for term in sorted((features[index] & terms) - covered)) / denominator
                for terms, denominator in zip(facet_terms, denominators, strict=True)
                if denominator
            ]
            gain = sum(gains) / len(gains) if gains else 0.0
            overlap = _overlap_share(candidates[index], selected)
            prior = 1 / math.log2(index + 2)
            utility = relevance_weight * prior + (1 - relevance_weight) * gain * (1 - overlap)
            scores.append((utility, index, gain, overlap))
        # Preserve the strongest original anchor; exact ties retain the native rank.
        utility, index, gain, overlap = scores[0] if not selected else max(scores, key=lambda item: (item[0], -item[1]))
        decisions.append(
            MarginalDecision(
                chunk_id=candidates[index].chunk_id,
                original_rank=index + 1,
                proposed_rank=len(selected) + 1,
                utility=utility,
                query_term_gain=gain,
                source_overlap_share=overlap,
                reason="retained_rank_anchor"
                if not selected
                else "marginal_query_coverage"
                if gain and relevance_weight < 1
                else "rank_fallback",
            )
        )
        selected.append(candidates[index])
        covered.update(features[index])
        remaining.remove(index)
    return MarginalRanking(
        ordered=tuple(selected),
        decisions=tuple(decisions),
        facet_hashes=tuple(hashlib.sha256(facet.encode()).hexdigest() for facet in facets),
        relevance_weight=relevance_weight,
    )
