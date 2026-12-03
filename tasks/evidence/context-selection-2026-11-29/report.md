# Bounded context selection — 2026-11-29

**Created:** 2026-11-29  
**Updated:** 2026-11-29  
**Status:** Engineering seam and OPEN diagnostics implemented; experimental alternatives rejected for promotion. Independent holdout, corrected semantic usefulness and generated-answer gates remain open.  
**Inspected revision:** `cde6cdd` and the current working tree.  
**Owner:** [EVIDENCE-002](../../quality/TASK-RAG-EVIDENCE-002-bounded-context-and-required-facet-coverage.md).

## Existing implementation and confirmed gap

The saved exact Dense 306-query OPEN V2 capture, original-to-projection proofs, `EvidenceCoverage`, 2,048/4,096-token repeats and top-20 repeat already existed. They were reused unchanged. Historical context packing stops at the first overflowing whole chunk. No qualified final context selection policy was exposed by the application.

Added a pure, inactive selection seam in `apps/workbench/retrieval/context_selection.py`. The default policy preserves ranked-prefix behavior. Explicit experimental alternatives scan past an oversized candidate or additionally suppress an exactly contained occurrence. It accepts no questions, gold labels, frozen references or model verdicts. It retains unchanged candidate text and original locators, checks workspace/generation/version/content hashes, limits input to 50 unique candidates, emits a decision for every candidate and records source-content and actual serialized token counts separately. Empty packs are explicit; presence never establishes semantic sufficiency.

Decision reasons are `selected`, `budget_exceeded`, `prefix_stopped`, `item_limit` and `contained_source_span`. Containment records the retained source occurrence. No retrieved passage is silently shortened. The canonical envelope marks source content as untrusted data and contains exact identifiers/locators; full-envelope budgeting includes that overhead. The historical source-only unit remains explicit and does not claim provider request admission.

## Actual Enterprise reuse

Inspected pinned donor revision `955fd049949d3fc462d555be14774e4b255aa15c` through GitHub after its repository RAG transport returned unavailable:

- [`evidence_selection.py`](https://github.com/VibeInAMajor/enterprise-ai-development-pipeline/blob/955fd049949d3fc462d555be14774e4b255aa15c/src/enterprise_ai_pipeline/context/evidence_selection.py): adapted the exact same-source/version/occurrence containment guard to RAG character locators. Span overlap or equal text from a different occurrence is insufficient to discard evidence.
- [`context_pack.py`](https://github.com/VibeInAMajor/enterprise-ai-development-pipeline/blob/955fd049949d3fc462d555be14774e4b255aa15c/src/enterprise_ai_pipeline/context/context_pack.py): reused bounded whole-candidate admission, retained provenance, explicit counter identity and pack trust boundary. No donor role/domain requirements, orchestration or dependencies were ported.
- [`test_required_context_budget.py`](https://github.com/VibeInAMajor/enterprise-ai-development-pipeline/blob/955fd049949d3fc462d555be14774e4b255aa15c/tests/pipeline/test_required_context_budget.py) and [`test_context_pack_merge.py`](https://github.com/VibeInAMajor/enterprise-ai-development-pipeline/blob/955fd049949d3fc462d555be14774e4b255aa15c/tests/pipeline/test_context_pack_merge.py): adapted exact budget, feasible combination, repeated identity and conflicting-content refusal regressions.
- [`retrieval_fact_stages.py`](https://github.com/VibeInAMajor/enterprise-ai-development-pipeline/blob/955fd049949d3fc462d555be14774e4b255aa15c/src/enterprise_ai_pipeline/evaluation/retrieval_fact_stages.py): retained its distinction between indexed, candidate, selected and unknown downstream states through the existing local fact mapper. No claim of answer quality follows from source coverage.

## Matched OPEN experiments

Reused the unchanged saved ranks and existing independent source-span annotations: 306 queries, 261 answerable variants across 87 correlated families, 45 no-answer variants excluded from fact-coverage denominators, 31 original documents, 634 chunks and 657 reviewed required-facet observations. All arms use the same top-50 candidate pool, tokenizer `tiktoken:o200k_base`, original ranking and budget. Item caps are compared in separate 10- and 20-item experiments. Selection is frozen before annotation scoring.

| Item cap | Budget unit | Budget | Ranked-prefix complete contexts | Skip overflow | Exact containment |
| ---: | --- | ---: | ---: | ---: | ---: |
| 10 | Source content only | 2,048 | 240/261 | 240/261 | 240/261 |
| 10 | Source content only | 4,096 | 246/261 | 246/261 | 246/261 |
| 10 | Full serialized envelope | 2,048 | 223/261 | 223/261 | 223/261 |
| 10 | Full serialized envelope | 4,096 | 242/261 | 242/261 | 242/261 |
| 20 | Source content only | 2,048 | 240/261 | 240/261 | 240/261 |
| 20 | Source content only | 4,096 | 246/261 | 246/261 | 246/261 |

All paired complete-context changes are zero, including every EN/RU/UK and domain cohort. Family-clustered confidence intervals for those paired differences are `[0, 0]`. Containment found no qualifying contained candidate in this capture; it therefore matches skip-overflow rather than establishing a redundancy benefit.

The top-10 candidate ceiling is 246/261; top-50 contains all required facets for 255/261. At the 20-item, 4,096-source-token limit, ranked prefix retains 627/657 facets: nine facet observations are absent from the candidate pool and 21 are lost before final context. All required source anchors are present in indexed content for these source-fact diagnostics. These are not disjoint query failure counts. Per-facet indexed/candidate/top-10/context states, decisions and LIT-020 language variants remain in the protected paired records; sanitized LIT-020 stage records are included in [metrics](metrics.json).

Skip-overflow at 20 items increases mean source tokens from 3,892.8 to 4,015.0 and selected unjudged chunk occurrences from 3,275 to 3,728, with no additional complete facets or contexts. At 10 items and 2,048 source tokens it increases unjudged occurrences from 1,358 to 1,884 and consumes more tokens without completeness gain. Filling available budget is not an evidence-quality improvement. The alternatives are therefore **not promoted**.

At 10 items and a 4,096-source-token limit, the baseline actually serializes an average of 5,096.9 tokens; a true 4,096-token serialized envelope retains 242 complete contexts. These units must not be conflated. No provider request limit was changed. Full-envelope selection p95 in the first matrix was 11.5 ms for ranked prefix versus 59.4–60.4 ms for scanning alternatives; source-only selection was below 6.6 ms p95. These are local offline selection timings, excluding retrieval/model/network time, and not production throughput qualification.

Raw source-span overlap is reported as an original-character proxy; it is not semantic redundancy or irrelevant-token share. Sparse known-positive and unjudged counts remain distinct. Strict semantic usefulness, faithfulness, citation precision and cost per complete generated answer are explicitly unmeasured. The full serialized payload and hashes remain local for later authorized review.

## Checks and reproduction

- `hatch --version`: 1.18.2.
- Scoped selector unit suite: 22 passed, including exact serialized boundary, same-occurrence versus different-source/position containment, content integrity, workspace/generation/version fences, malformed token counters, empty results and bounded decisions.
- `hatch run workbench-api:python -m pytest -q apps/workbench/retrieval/tests --tb=short`: **63 passed, two database-dependent skips**.
- Scoped Ruff check/format and mypy passed for the production selector. Full application/library tests and provider execution were not required or run for this pure inactive seam.
- Existing loader reverified immutable capture/dataset/source/projection identity and reproduced all 306 historical source-budget controls. A separate artifact check remeasured actual serialized payloads, source text parity and budget bounds across both runs; metrics record the count and artifact hashes.

From the repository root in PowerShell, with the existing protected OPEN checkout:

```powershell
$env:PYTHONPATH = (Get-Location).Path + [IO.Path]::PathSeparator + (Resolve-Path '.local/evaluation-holdout/quality-check').Path
hatch -e workbench-api run python -m rag_quality.ranking.context_selection_replay --run context-selection-open-2026-11-29-v1
hatch -e workbench-api run python -m rag_quality.ranking.context_selection_replay --run context-selection-open-top20-2026-11-29-v1 --max-items 20 --budget-unit source_content
```

Run names are exclusive; reproductions must use new names. Historical captures and both result directories remain unchanged. The initial matrix binds its replay/frozen inputs but omitted a selector-file hash; this limitation is explicit in metrics. The subsequent top-20 replay binds both selector and replay. Independent artifact validation checks serialized evidence against original content and the exact tokenizer for both runs, without relabeling the historical evidence.

## Remaining gates and rollback

No independent unseen holdout was found at the documented `tasks/quality/holdout` path; its creation/freeze checklist remains open. Only existence/filename metadata was inspected, not any sealed labels. Corrected full Semantic Review and calibrated selected-pack usefulness are still required before semantic promotion. Generation/validated-answer metrics remain unavailable without the separately owned generation workflow. No acceptance threshold was lowered, no new reference answers were written and no failed experiment was relabeled successful.

The ordinary search and evaluation controls still use their existing implementations. The new selector is not registered in an HTTP profile or caller default. Rollback removes the unused seam and new replay without changing persisted corpus, profile identity, source bytes, model configuration or historical evidence. Provider and local model request counts, database mutations and new paid costs were all zero.

## Independent review and containment correction

An independent source and metric review reproduced a provenance defect in the new experimental containment guard: equal child text anywhere in the parent's text could suppress an occurrence whose declared character interval held different text. The guard now requires the exact relative source slice to equal the child text. If transformed or ambiguous locators cannot prove containment, both candidates remain. New regressions cover wrong intervals, repeated text at another occurrence, and Unicode with a nonzero parent offset.

The corrected selector has **25 passing scoped tests**; Ruff, format checking and mypy pass. Current selector SHA256 is `1efa596c7926cc174d0674aacf60ecaeb357f933e71b7433454cdeccaa725a9b`. No original run artifact, input hash, metric, source record or promotion decision was overwritten. The corrected predicate is strictly narrower and all historical experimental containment arms recorded zero containment decisions, so it cannot change their selected packs or negative aggregate conclusions. No matched replay was needed for this implication; the three new boundary regressions exercise the changed behavior directly.

The review confirmed the 261-answerable denominator, separate 45 no-answer variants, correlated-family confidence intervals, matched candidate/item/budget controls and absence of gold inputs to the selector. Serialized 2,048-token skip-overflow retains two additional individual facets (586 to 588), while complete contexts stay 223/261 and evidence density declines; this does not contradict the reported absence of complete-context improvement. Independent holdout, calibrated semantic usefulness and generated-answer metrics remain unqualified.
