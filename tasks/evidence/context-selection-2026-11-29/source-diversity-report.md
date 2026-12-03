# Source-diversity experiment and section 7 coverage audit

**Created:** 2026-11-29  
**Updated:** 2026-11-29  
**Status:** NO-GO for source round-robin; remaining retrieval requirements are explicit.  
**Owner:** [EVIDENCE-002](../../quality/TASK-RAG-EVIDENCE-002-bounded-context-and-required-facet-coverage.md).  
**Evidence:** [Sanitized metrics](source-diversity-metrics.json); original [18-arm report](report.md) and historical artifacts remain unchanged.

## What the original 18 arms cover

The original matrix combines three policies with budget units, sizes and item caps. Eighteen arms do not represent eighteen retrieval algorithms. The policies test stop-at-first-overflow, scanning past overflow, and exact same-occurrence containment. The selector has no question, reference, facet-label or judgment input.

| Requested behavior | Actual coverage |
| --- | --- |
| Token-efficient bounded packing and exact provenance | Implemented and verified with separate source-content and serialized-envelope budgets. |
| Overlap-aware deduplication | Exact containment is implemented; no qualifying containment occurred in the saved capture. Partial source-span union is not implemented. |
| Redundancy reduction | Original-character overlap is measured as a proxy. Calibrated semantic redundancy reduction remains unqualified. |
| Evidence diversity | This additional source-diversity proxy was tested and rejected. Different sources do not establish different useful facts. |
| Marginal information contribution | Not implemented. Whole-chunk rank and provenance do not measure incremental supported facts. |
| Query-facet coverage | Independently scored after selection. Runtime facet-balanced selection is not implemented. |
| Bounded neighboring evidence expansion | Not implemented. Existing source/chunk lookup does not constitute a qualified generation-fenced expansion policy. |
| Decomposition, multilingual query analysis, complementary fusion and targeted missing-facet retrieval | Not implemented by these experiments. Profile schema fields and planned tasks are not executable retrieval flows. |

The existing source-fact scorer localizes indexed, candidate, ranked-top-10 and context loss. Generated/validated-answer loss remains unavailable without the separately owned generation workflow. Neither the original matrix nor this experiment closes all of attachment section 7.

## Why test source diversity

Before consulting outcome labels, a diagnostic over all 306 saved OPEN top-50 pools found multiple sources in every pool. At the unchanged 4,096-source-token, ten-item baseline, 71 packs selected only one source; the dominant selected source occupied a mean 71.87% of selected items. Mean selected-source count was 2.41. Mean original-character overlap was only 1.146%, giving little support for treating character duplication as the principal explanation.

One deterministic change was then frozen: traverse sources in order of their first original candidate rank, take one candidate from each source per round, and preserve rank within each source. All 50 original candidates remain available. This source round-robin order enters the unchanged `ranked_prefix/v1` pure selector; budget admission, first-overflow stopping, item cap, source text and provenance are unchanged. No query, gold fact or reference enters the ordering function. This is an experiment in source diversity, not a semantic marginal-information algorithm.

## Matched full OPEN outcome

All **306 queries** were replayed: **261 answerable variants from 87 correlated families**, plus 45 no-answer variants excluded from fact-coverage denominators. Four controls and four experimental arms use identical top-50 candidates, ten-item limits, `tiktoken:o200k_base`, and the same 2,048/4,096 budgets. All **2,448 packs were frozen before source-fact scoring**.

| Budget unit | Budget | Baseline complete contexts | Source round-robin | Paired gains / losses | Retained facets, baseline → experiment |
| --- | ---: | ---: | ---: | ---: | ---: |
| Source content | 2,048 | 240/261 | 190/261 | 3 / 53 | 616 → 532 / 657 |
| Source content | 4,096 | 246/261 | 217/261 | 3 / 32 | 626 → 580 / 657 |
| Serialized envelope | 2,048 | 223/261 | 172/261 | 0 / 51 | 586 → 494 / 657 |
| Serialized envelope | 4,096 | 242/261 | 197/261 | 3 / 48 | 620 → 551 / 657 |

At 4,096 source tokens, mean selected sources among answerable queries increased **2.18 → 6.02**, while complete contexts fell by **11.11 percentage points**. The existing family-clustered bootstrap gives a 95% paired interval of **−18.39 to −4.21 percentage points**. Unjudged selected occurrences increased **2,170 → 2,272**; unjudged does not mean irrelevant. The three gained variants are one correlated Kubernetes family, while losses affect every domain and all three languages. The full serialized 4,096-token arm loses 17.24 percentage points overall, with a 95% interval of −25.29 to −9.96 points. No gate is lowered to admit these results.

The result is **NO-GO**. Preferring a different source can evict additional necessary facts from the relevant source. Source diversity alone does not establish useful evidence diversity. The top-50 candidate ceiling remains 255/261; this ordering changes no candidate-retrieval coverage. LIT-020 variants remain in the paired artifact and sanitized regression metrics. These findings justify retaining the ranked baseline while the independently owned marginal/facet and candidate-retrieval gaps remain open.

Reordering p95 was 0.055 ms; selection p95 ranged from 6.0 to 11.7 ms across this matrix. These are local offline timings, excluding retrieval, network and generation. Semantic usefulness, redundancy, faithfulness, citation precision and cost per complete generated answer remain unmeasured.

## Reproduction and verification

The protected existing quality checkout owns the additive modules `rag_quality.ranking.context_diversity_diagnostics`, `context_diversity_replay` and `context_diversity_validate`. They reuse the existing immutable-capture loader, original-to-projection checks, candidate constructor, pure selector, token counter, `EvidenceCoverage` and clustered statistics. No donor algorithm was reinvented or imported into the application; the prior Enterprise containment/bounded-pack reuse remains unchanged.

```powershell
$env:PYTHONPATH = (Get-Location).Path + [IO.Path]::PathSeparator + (Resolve-Path '.local/evaluation-holdout/quality-check').Path
hatch -e workbench-api run python -m rag_quality.ranking.context_diversity_diagnostics
hatch -e workbench-api run python -m rag_quality.ranking.context_diversity_replay --run context-selection-source-diversity-open-2026-11-29-v1
hatch -e workbench-api run python -m rag_quality.ranking.context_diversity_validate
```

The replay run name is exclusive; reproduction requires a new name. Validation rechecked all 2,448 packs independently: exact candidate permutation and within-source ordering, unchanged original text/locators/hashes, actual serialized payloads, exact token counts, ten-item bounds and each declared budget. Both original source-budget controls reproduced their historical identities. Input, selector, replay, summary and paired-artifact digests are recorded in metrics. The selector remains SHA256 `1efa596c7926cc174d0674aacf60ecaeb357f933e71b7433454cdeccaa725a9b`; its API and defaults are unchanged.

`hatch -e workbench-api run python -m pytest -q apps/workbench/retrieval/tests/test_context_selection.py` passed all **25 tests** after this experiment. The application selector source was unchanged, so no additional application-wide or browser suite was needed for these additive offline artifacts.

No provider calls, local model calls, database mutations, holdout-content accesses, paid costs or production-default changes occurred. Existing historical result directories were not modified.

## Concrete holdout dependency

The documented `tasks/quality/holdout/` directory is absent. No sealed questions or labels were inspected. The existing [local holdout execution contract](../../quality/DATASET-001-AGENT-EXECUTION-AND-HOLDOUT.md) requires `CORPUS_MANIFEST.md`, `QUESTIONS.md`, `REFERENCE_ANSWERS.md` and `VALIDATION.md`, with actual original-source/version hashes, new source/query-family-separated questions, complete source-supported reference facts and alternatives, no-answer corpus checks, a second source-verification pass, frozen revision/file digests and exclusion of labels from indexing/tuning. New translations or paraphrases of the exposed OPEN families cannot establish a fresh holdout.

This requires an actual dataset artifact and validation, not an additional approval, reviewer account or special storage system. Its author-known local split must be described accurately; it is not a blind independent certification. This bounded experiment neither fabricated a substitute nor used holdout feedback to tune the rejected policy.
