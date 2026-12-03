"""Bounded observations of returned candidates, independent of query/source contents."""

from collections.abc import Sequence

from apps.workbench.observability.tracing import RetrievalStrategy, StageSpan, trace_stage
from apps.workbench.persistence.models import LexicalHit, VectorHit


def observe_retrieval_candidates(
    span: StageSpan, hits: Sequence[LexicalHit | VectorHit], *, strategy: RetrievalStrategy, top_k: int
) -> None:
    """Reuse the active retrieval trace without changing results or claiming another ranking step."""
    span.set_retrieval(
        strategy=strategy, top_k=top_k, reason="candidate_limit" if len(hits) > 50 else "returned_candidates_complete"
    )
    try:
        for hit in hits[:50]:
            with trace_stage(span.stage) as candidate:
                candidate.set_retrieval(strategy=strategy, top_k=top_k, reason="returned_by_rank")
                candidate.set_retrieval_candidate(
                    candidate_id=hit.chunk.chunk_id,
                    rank=hit.rank,
                    score=hit.score if isinstance(hit, LexicalHit) else hit.distance,
                    score_type=hit.score_type,
                )
    except Exception:
        # Optional diagnostics cannot change an already completed, authorized retrieval.
        span.retrieval_reason = "diagnostic_unavailable"
