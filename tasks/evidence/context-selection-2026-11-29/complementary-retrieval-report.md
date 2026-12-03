# Bounded lexical, query-clause, fusion and neighbor experiments

**Created:** 2026-11-29  
**Updated:** 2026-11-29  
**Status:** Experimental engineering implemented; no new policy promoted. Native OR/RRF fail the quality comparison. Source neighbors recover some missing facts but do not improve the direct context baseline.  
**Owners:** [LEXICAL-001](../../quality/TASK-RAG-LEXICAL-001-natural-language-query-policy.md), [HYBRID-001](../../quality/TASK-RAG-HYBRID-001-dense-lexical-rrf-fusion-and-profile-execution.md), [EVIDENCE-002](../../quality/TASK-RAG-EVIDENCE-002-bounded-context-and-required-facet-coverage.md).  
**Evidence:** [Lexical/fusion metrics](complementary-retrieval-metrics.json) · [Neighbor metrics](neighbor-pool-metrics.json).

## Implemented owners and actual donor reuse

The local Enterprise checkout contains the exact requested commit `955fd049949d3fc462d555be14774e4b255aa15c`. Actual source and associated regressions were inspected, not only documentation. The user confirmed ownership and unrestricted reuse.

- [Query analysis](../../../apps/workbench/retrieval/query_analysis.py) adapts donor `context/query_decomposition.py` v7: preserve the full original query, protect quoted code, keep dependent EN/RU/UK modifiers with their subjects, group excess clauses instead of dropping the tail, and cap original-plus-hint queries at eight. Current RAG has no qualified repository navigation route, so donor filesystem/symbol routing was not imported. These are explicit clause hints, not inferred gold facets or a language model translation service.
- [Rank fusion](../../../apps/workbench/retrieval/hybrid.py) adapts donor `rag/retrieval_fusion.py`: preserve each plane/query's original rank and native score, use its best rank per plane for RRF, retain all provenance, reject conflicting canonical material and query-local ranks/scores, and use deterministic ties. Donor multi-query order-reversal, source-mismatch and no-manufactured-votes tests were adapted. Haystack's existing `DocumentJoiner` RRF was inspected; its document-only merge/score normalization does not retain this query-local signal contract. No second provider client or persistence service was introduced.
- [Neighbor navigation](../../../apps/workbench/retrieval/neighbors.py) reuses the existing context-candidate integrity/scope checks and bounded source-authority pattern exercised by donor follow-up-source tests. No general character-adjacency algorithm was present in the pinned donor, so the small new owner navigates the caller's already indexed catalogue. It preserves whole occurrences, original hashes and source/version identity, rejects stale workspace/generation/profile/material, caps catalogue size at 10,000 occurrences/50 MiB, caps output at 50 candidates and records every previous/next decision. New neighbors have `source_neighbor` origins and parent ranks, never invented cosine scores.

These seams have no MAF, provider, database or model dependency. They are not registered as Live profiles and do not change ordinary lexical/Dense execution, retrieval defaults or corpus contents.

## Frozen native lexical capture

Existing native AND diagnostics were already complete: all 306 full natural-language questions returned no matches. Existing OR probes recorded counts without ranked alternative pools. The new capture therefore supplied the verified 634 frozen chunk bodies to parameterized PostgreSQL `simple`-dictionary functions in a repeatable-read, read-only transaction. It measured native OR ranks and `ts_rank_cd`, capped native terms at 32 and ranks at 50, and preserved score direction and chunk-ID ties. This is an actual native-function measurement over the saved authorized corpus, not a claim that the current Live database contains that old corpus or that a new HTTP profile was qualified.

The full AND control remained **0/306**; native OR was nonempty **306/306**. Ninety-one questions produced additional explicit clauses, giving 508 distinct original/hint queries; none exceeded the 32-lexeme cap. The complete native capture froze before source-fact scoring (SHA256 `0f4df1102eea1a9ef7352668e2313bb142628d89e5536fc2e532554dc78683dd`). Native capture wall time was 2.04 seconds for the whole matrix; no individual production latency is inferred from that batch timing. No database mutation or inference occurred.

## Matched lexical, fusion and clause results

All 306 OPEN queries were replayed, with the same 261 answerable variants, 87 correlated families, 657 required-facet observations, ten-item context cap and tokenizer. The 45 no-answer variants are excluded from fact-coverage denominators; a raw hit is not an answerability decision. Each ranking and all 4,896 context packs froze before labels were scored.

The control consumes Dense50. The fusion arm consumes Dense25 + lexical25, at the same maximum 50 retrieval positions, with RRF constant 60. The subsequent clause arm changes only allocation of those 25 lexical positions across the unchanged original query and its bounded clause hints. Independent queries do not manufacture extra votes for the same retrieval plane.

| Measurement | Dense50 control | Native OR50 | Dense25 + OR25 RRF | Same budget with clause hints |
| --- | ---: | ---: | ---: | ---: |
| All-facet candidate ceiling at 50 | 255/261 | 158/261 | 252/261 | 252/261 |
| Required facets in candidate pool | 648/657 | 416/657 | 641/657 | 641/657 |
| Complete contexts, 2,048 source tokens | 240/261 | 76/261 | 207/261 | 202/261 |
| Complete contexts, 4,096 source tokens | 246/261 | 99/261 | 230/261 | 229/261 |
| Complete contexts, 2,048 serialized tokens | 223/261 | 67/261 | 169/261 | 163/261 |
| Complete contexts, 4,096 serialized tokens | 242/261 | 85/261 | 222/261 | 216/261 |

Native OR contributes known facts absent from Dense top ten on only **four answerable variants**, below the already declared five-case minimum for useful lexical complementarity. It recovers **none** of the nine required-facet observations missing from Dense50. Fusion and clause fusion also recover none and each loses seven previously present candidate facts. Nonempty results are therefore insufficient: these arms are **NO-GO**, and no lexical/fusion profile is activated. Per-language/domain results, family-clustered paired intervals, original native signals and source-fact stage records are retained in the frozen artifacts/metrics. Semantic usefulness, irrelevant-token share and generated-answer quality remain unqualified.

## Separate indexed-neighbor pool experiment

The neighbor arm uses the complete verified 634-occurrence catalogue, Dense25 anchors and at most 25 distinct immediate indexed previous/next occurrences, bound to the same workspace, source versions, generation and retrieval-profile fingerprint. It reads no unindexed original text. Anchors remain first, so expansion is explicitly separated from any later reranking or context-policy change.

Across all 306 queries, the arm added 5,081 indexed-neighbor occurrences, with bounded decisions for already-present, missing and capped neighbors. All pools and 2,448 context packs froze before fact scoring. It recovered **three of the nine** Dense50-missing required-facet observations, but lost **six** other candidate facts under the same 50-candidate cap. Total retained facts changed **648 → 645/657**, while the complete candidate ceiling stayed **255/261**. This is a measured tradeoff, not a universal recall gain.

As designed, the anchors-first ten-item ranked-prefix contexts are byte-identical to the baseline: source-token controls remain **240/246** and full-serialized controls **223/242** complete contexts at 2,048/4,096. Appending neighbors does not itself place them in an already bounded context. The frozen pool can support a separately declared comparison using an independently frozen selector, but this report makes no combined-policy or production-promotion claim.

## Verification, reproducibility and remaining boundaries

The existing protected quality package owns the additive `complementary_retrieval_capture`, `complementary_retrieval_replay` and `neighbor_pool_replay` modules. Existing immutable-capture/source-projection verification, `EvidenceCoverage`, token accounting and family-clustered statistics were reused. Run names are exclusive; historical Dense, reranker and prior 18-arm artifacts remain unchanged.

Independent validation passed for all **7,344 new packs**, rechecking candidate cardinality/order, unchanged exact source bodies and locators, actual serialized trust-boundary payloads, exact token counts/budgets, indexed adjacency, parent authority and absence of fabricated neighbor scores. Summary and paired-file hashes are published in metrics; source-bearing payloads stay in the existing protected run directories. The validation script is `.local/workbench-agent-operations-geometry-verification/validate_complementary_artifacts.py`.

Focused query/fusion/neighbor tests: **36 passed**, including the subsequent native-coordinate regression. Scoped Ruff, format checking and mypy pass for the three source modules. No full application/browser run is inferred from these pure offline checks; broader integration remains the parent task's separate record.

When the existing context codec gained explicit native PDF coordinate planes, independent integration review found that block-local PDF coordinates cannot establish global source adjacency. The neighbor owner now leaves those anchors unexpanded with `unsupported_coordinate_plane`; only original-text coordinates admit this indexed adjacency policy. This conservative source-identity refinement does not qualify a PDF neighbor algorithm. All 306 frozen OPEN neighbor pools, including candidate bytes, parent origins and decision reasons, remain exact under the refinement; historical experiment files are unchanged. The current neighbor source hash is `c48f8a9296a13aa03ac8e7801b2dc7fd25d00d9135c40a748f4709178411cbdd`; the original measured source hash remains in its immutable run metadata.

A read-only probe of the configured main development database found **zero exact content/vector matches for the 634 frozen chunks**, under the frozen 2,560-dimensional embedding-profile fingerprint. Unrelated current vectors were not reused and other projects/databases were not crawled. Semantic vector MMR would require coherent saved vectors or a separately governed local embedding run; lexical novelty must remain labeled as a proxy.

No paid/provider calls, new local model calls, database writes, holdout-content accesses or production-default changes occurred in these experiments. All policies and outcome artifacts were frozen before the separately authorized holdout source-verification handoff. No holdout feedback may tune them. Calibrated selected-evidence usefulness, real Live hybrid/neighbor integration, multilingual semantic query analysis and generated/validated-answer metrics remain separate unresolved acceptance gates.
