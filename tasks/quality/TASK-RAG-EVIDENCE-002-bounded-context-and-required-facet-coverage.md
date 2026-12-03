# TASK-RAG-EVIDENCE-002 — Select sufficient, provenance-preserving evidence within a fixed context budget

**Created:** 2026-11-24  
**Updated:** 2026-11-29
**Status:** PARTIAL — bounded selection, query-term marginal ranking, fusion and neighbor experiments implemented. Compact citation serialization improves matched OPEN and independent R2 coverage, but R2 fails the unchanged 95% gate: NO_GO for promotion. Corrected full semantic usefulness and answer-quality gates remain open.
**Priority:** P0  
**Dependencies:** [QUALITY-001](TASK-RAG-QUALITY-001-current-stack-evidence-retrieval-optimization.md), [HYBRID-001](TASK-RAG-HYBRID-001-dense-lexical-rrf-fusion-and-profile-execution.md) or qualified exact baseline; [RERANK-002](TASK-RAG-RERANK-002-qualified-reranking-integration.md) only if GO; [DATASET-001](TASK-RAG-DATASET-001-independent-evidence-gold-set.md); coordinate [CHUNK-004](../../tasks/TASK-RAG-CHUNK-004-policy-benchmark-and-tiered-enrichment.md) and CONTENT-005 for richer evidence later.  
**Repository snapshot inspected:** d6cba6580e308fbb37266b779dce5b6880309a44  
**Target:** tasks/quality/TASK-RAG-EVIDENCE-002-bounded-context-and-required-facet-coverage.md  
**Implementation order:** [Quality roadmap](IMPLEMENTATION_ORDER.md)

## A. Title

Select sufficient, provenance-preserving evidence within a fixed context budget

## B. Context / Problem

Top-k ranking does not guarantee all required facets fit the final context. Overlapping chunks can waste tokens, and similar text can erase distinct source occurrences.

## C. Current Repository State

[vector_search_snapshot](../../apps/workbench/postgres/postgres.py) and [projection](../../apps/workbench/api/projection.py) preserve source/version/chunk/page; [chunk policies](../../apps/workbench/chunking/chunking_profiles.py) and native token admission exist. [API contracts](../../apps/workbench/contracts/schemas.py) returns ranked passages, not an approved generator context pack. CHUNK-004 plans hierarchy and evidence expansion; CONTENT-005 owns future original asset resolution. No final context selector is qualified.

## D. Goal

Produce bounded evidence context with exact source locators, transparent omissions and measurable all-required-facet coverage, without introducing a generator.

## E. Scope

Candidate deduplication by occurrence/overlap, context token accounting, deterministic selection/diversity policy, provenance and per-facet evaluation; optional already-supported bounded neighbor expansion only if tested.

## F. Non-Goals

No gold labels as runtime inputs; no generation, OCR, invented page/citation, arbitrary multi-hop agent, new asset resolver or hierarchy implementation owned by CHUNK-004.

## G. Architecture / Boundaries

Application context-selection policy consumes existing typed ranked results; token estimator and source lookup reuse owners; original source version remains authority.

## H. Contracts / Interfaces / Data Model

Context pack carries selected ordered evidence IDs, original source/version/chunk/span/page, token count with declared tokenizer, policy revision, dropped IDs/reasons and generation. Offline evaluator maps pack to gold required facets. No claim runtime knows all gold facets.

## I. Repository Files / Components Impacted

Extend retrieval orchestration and evaluation owners, [API contracts](../../apps/workbench/contracts/schemas.py) only if explicitly required; reuse current token counter/seams and source provenance. No new ingestion store.

## J. Implementation Requirements

### Query-facet marginal coverage experiment — 2026-11-29

Before inspecting outcomes, freeze a source-neutral query-aware alternative with the original top-ranked occurrence retained. Reuse Enterprise's original-query-plus-clause decomposition and query-participation principles. Score marginal coverage of observed query terms across explicit clauses, balanced against the original logarithmic rank prior; test only the predeclared relevance weights 0.5 and 0.8. Exact same-occurrence source overlap may reduce novelty only when original intervals and overlapping text agree. These are lexical query-coverage and source-overlap proxies, not inferred semantic fact coverage. Keep full original source text, candidates, context budgets and tokenizer unchanged; rank fallback is explicit when no lexical query signal exists. Freeze all OPEN packs before scoring against source facts, then freeze any winning policy before a single independent holdout evaluation. Gold labels, reference answers and Semantic Judge verdicts never enter runtime ranking. A failed strategy remains inactive and cannot lower the existing quality gates.

### Compact citation wire experiment — 2026-11-29

Compare the unchanged full-provenance wire with an explicit compact-citations wire at matched serialized token budgets, using unchanged ranked candidates and whole source text. The compact wire contains ordered evidence IDs/content, one workspace/generation scope and the SHA256 of a canonical ordered provenance catalog. Full source/version/original-span/content hashes remain in the typed selected-occurrence sidecar and are bound to the request; no provenance is discarded. Verify canonical wire bytes, evidence identity/order/content and sidecar scope before generation admission. A model may cite only supplied evidence IDs; source locations resolve locally through the sidecar. Keep the original serializer/defaults and source-content controls unchanged. Report a wire-efficiency gain separately from a candidate/source relevance gain; do not equate metadata compression with semantic quality. Freeze this factor independently of marginal ranking/fusion before any combined experiment or holdout run.

### Current implementation audit and controlled selection work — 2026-11-29

Inspected revision `cde6cdd` and the current working tree. The exact Dense 2,048/4,096 and top-10/top-20 repeats below are implemented diagnostics, not missing infrastructure. The owning `budget_prefix` deliberately stops at the first overflow; production search still returns ranked candidates and has no qualified final context selector. Preserve that historical control and all saved captures.

Implement a pure provider-neutral selection seam in `apps/workbench/retrieval/context_selection.py`, with focused adjacent tests. Adapt the pinned Enterprise `context/evidence_selection.py` same-occurrence exact-containment guard and `context/context_pack.py` bounded packing pattern to existing RAG source/version/character locators; do not port its orchestration or gold/domain requirements. Preserve original candidate records, rank order, scope/generation/version fences and per-candidate machine-readable decisions. Compare stop-at-first-overflow, skip-oversized, and the additional exact-containment suppression arm separately, using identical frozen candidate pools, item caps and budgets. The selector accepts no gold labels, references or judge output.

The protected existing OPEN replay owns input verification, canonical serialized artifacts, equal-budget source-fact scoring, paired family/language/domain cohorts and LIT-020 regression records. Report source-content-only historical counts separately from actual serialized context counts and run matched comparisons under both budget units. No new retrieval requests, model calls, corpus mutation, automatic neighbor expansion or production profile activation. Independent holdout, calibrated semantic precision/usefulness and generated-answer/cost gates remain explicitly unqualified until their existing owners supply valid evidence; never mark those gates complete from OPEN span coverage.

The additional source-diversity diagnostic varies only candidate traversal: rank-stable source round-robin through the unchanged pure ranked-prefix selector, compared on the full frozen OPEN top-50 pool at matched ten-item and 2,048/4,096 source/serialized budgets. Freeze selections before scoring and retain original rank provenance. Source diversity is a proxy; it does not implement semantic marginal contribution, query-facet balance or neighboring expansion. Preserve a measured NO-GO and keep those remaining capabilities explicit rather than counting parameter arms as distinct retrieval algorithms.

The subsequent controlled neighbor-pool arm consumes only a complete caller-authorized indexed catalogue bound to the same workspace, generation and retrieval-profile fingerprint. Keep Dense25 anchors followed by at most 25 unique immediate previous/next indexed source occurrences, with whole unchanged text, source/version/original hashes, bounded character gap and explicit parent/direction/omission reasons. Reject missing or changed anchor material and mixed identities before expansion. Do not read unindexed original-source text, create synthetic cosine scores or silently rerank appended neighbors. Compare the resulting at-most-50 candidate ceiling against Dense50 before interpreting context selection; an anchors-first ranked-prefix pack may legitimately be unchanged. Freeze this separate pool before source-fact scoring, without database/model/holdout access or production activation.

1. Define fixed final context budget independent of top-k; count actual serialized payload including separators and evidence labels. Pin tokenizer or explicitly label proxy until generation tokenizer exists.
2. Compare rank-order baseline vs bounded redundancy suppression/diversity and supported neighboring chunks. Preserve distinct source occurrences, version scope, exact identifiers and numeric/table evidence; never merge incompatible versions or truncate across required source anchors silently.
3. Evaluate candidate recall vs selected-context recall, all-required-facets, primary hit, duplication ratio, token utilization, source provenance and latency at equal budget; use tuning labels only. Select minimal policy with measured benefit; report missing/omitted evidence.
4. Define typed insufficient/empty pack result for ANSWERABILITY; selection alone does not certify sufficiency or answerability. Retain stable locators for GENERATION-001.

Keep the existing 10,000 active chunks / 50 MiB corpus envelope and per-file limits (TXT/MD/Python 1 MiB; qualified text PDF 8 MiB/32 pages). Target 100–300 small documents, 1k–5k chunks only if measured within these bounds. No ANN, large-file ingestion, OCR, new parser or enterprise authorization prerequisite for this local quality phase. Retain existing RLS, source/version/profile/generation checks, shared model admission and exact float32 oracle. Follow [AGENTS.md](../../AGENTS.md) and [docs-website/ENGINEERING.md](../../docs-website/ENGINEERING.md); reuse existing owners, provider-neutral contracts and semantic names, no task IDs in code identifiers. Reinspect actual code/tests before implementation and amend A–O before scope expansion.

### Source chain and noise accounting — 2026-11-26

Implement context-to-original chain validation using existing source/version/locator metadata; no new asset resolver here. Report verified source-support/locator coverage, duplicate and irrelevant assessed token share, candidate ceiling vs selected pack, broken links and missing facts. Preserve actual serialized pack and hash locally for later NAG tests; label unjudged content unknown, not irrelevant. Compare bounded original paragraph/section neighbor expansion only where existing ownership permits and source integrity holds. [Quality/content plan](RAG_QUALITY_AND_CONTENT_UNDERSTANDING_PLAN_2026-11-26.md) sections 4.2/4.3/4.5 define metrics; final answer-chain links belong to QUALITY-003.

### Correct residual context losses on cleaned corpus — 2026-11-26

Use the [matched cleaned baseline](../evidence/quality-2026-11-25/report.md): 246/261 all-facts@10, 240/261 all-facts in fixed 2048 source-content tokens. These aggregate differences are not a disjoint six-case loss count; inspect actual raw candidates and pack membership. Compare the existing stop-at-first-overflow ranked prefix against bounded skip-oversized/deduplication/coverage-diversity policy and source-preserving neighboring evidence when supported, without gold labels in selection. Count actual serialized context separately from the historical source-content-only budget; compare at matched budgets and report missing facets, duplication, selected/dropped IDs and source fidelity. Target >=95% all-facts in fixed context where feasible; if candidate ceiling is below target route upstream instead of hiding losses by raising budget. Preserve current source mapping and use existing local UI functional acceptance.

### Exact Dense context budget repeat — 2026-11-28

The local exact Dense evidence replay uses a 4,096-token context budget and retains 2,048 as its historical control. Freeze the cleaned OPEN V2 snapshot, original ranks, ten-chunk cutoff, whole-chunk ordered prefix, `o200k_base` source-content counter and existing fact annotations. Check paired gains, losses, token utilization and the unbudgeted top-ten ceiling on the same 306 queries. Keep the existing 95% target and exclude the 45 no-answer variants from the fact-coverage denominator.

The repeat uses the protected local quality caller `rag_quality.ranking.exact_dense_context_replay`. The Workbench exact search endpoint returns ranked candidates. This offline experiment measures the evidence-budget change using the saved candidates, with the original 2,048-token capture as the identity control. The local reranker's 4,096-token pair limit is independent of the selected-context budget. [Measured 4,096-token repeat](../evidence/reranker-2026-11-28/report.md#exact-dense-4096-confirmation)

### Exact Dense candidate depth repeat — 2026-11-28

Freeze the previous exact Dense top-ten, 4,096-token run as the control. Compare a twenty-chunk prefix at the same 4,096-token budget using the same saved exact ranks, OPEN V2 source facts, `o200k_base` content counter and stop-at-first-overflow packing. Report whether the packed context actually goes past ten chunks, its paired change in required-fact coverage, and the top-twenty candidate ceiling before packing. Keep the 95% diagnostic target and exclude no-answer variants from fact coverage. The protected local quality caller `rag_quality.ranking.exact_dense_context_depth_replay` owns the new repeat. The original candidates and the prior exact Dense controls remain the provenance records. The reranker's pair limit remains 4,096 tokens. [Measured top-20 repeat](../evidence/reranker-2026-11-28/report.md#exact-dense-top20-at-4096)

### Strict useful-context evaluation — 2026-11-27

Use [reopened DATASET-002](TASK-RAG-DATASET-002-source-grounded-ranking-judgments.md) and external [MAF Semantic Judge](../maf/TASK-MAF-002-semantic-judge-agent.md) for offline assessment of actual selected packs, not runtime selection. Distinguish useful direct/partial/support evidence from topical-only/wrong-scope/contradictory fragments and duplicate or irrelevant spans inside a partly relevant chunk. Judge exact question constraints and required facts; validate useful spans against supplied text; measure useful chunk precision and source-content token usefulness only with justified mapped spans and an explicit tokenizer, with unknown coverage separate. Proposed local useful-chunk precision >=0.90, irrelevant rate <=0.10, all-facet coverage >=0.95 at matched budget; freeze proposed thresholds before experiments, report trade-offs/unknowns without lowering existing gates. Compare minimal sufficient pack against raw candidates and include the three reported regression families. Do not fill a fixed K/budget with unrelated results just because capacity remains. Gold and judge outputs may only be used for offline scoring, not leaked into runtime selector. Existing local policy must execute with MAF disconnected.

For the authenticated completed cohort, map only the judge's exact supplied-fragment span annotations to source-occurrence tokens. Reuse the pinned offline `o200k_base` encoding and its exact token bytes; convert verified Unicode source intervals to UTF-8 byte intervals, merge same-kind overlaps and classify only wholly covered tokens. Unannotated text, tokens crossing annotation boundaries and conflicting annotation labels remain explicitly unknown. Publish annotation coverage and conservative category-share bounds; a strict whole-context token share stays unavailable unless all tokens are classified. This additive offline diagnostic does not admit a new judgment, infer negative labels from omissions, alter historical scores, change quality gates or provide gold annotations to runtime selection.

## K. Security / Governance / Observability

Use server-derived WorkspaceContext, FORCE RLS, immutable source/version/profile/generation fences, disposable owned test DB and approved local model resources. Treat query and retrieved content as untrusted; no executable document instructions, cross-tenant data, secrets, raw vectors, private content or model payloads in ordinary logs. Restricted fixtures/labels and artifacts have explicit access, license, retention and safe identifiers. Reuse [OPS-001](../../tasks/TASK-RAG-OPS-001-tracing-evaluation-and-search-quality-gates.md) telemetry; no new telemetry platform.

No user-visible unsupported original asset links; no label leakage or prompt instructions from source.

## L. Testing / Evaluation / Runtime Verification

Token boundary, duplicate occurrences, repeated overlapping spans, multi-document facets, contradictory active evidence, empty result, stale/cross-workspace expansion, deterministic budget and source parity.

Run hatch --version and configured scoped Hatch workbench-api:check/test/types, actual disposable PostgreSQL/qualified local model tests where applicable; web typecheck, format:check, test and build if touched. Record commands, versions, exit codes, test counts, skips and actual artifacts. A mock is not a runtime measurement.

## M. Acceptance Criteria

- [x] Context pack never exceeds declared budget and retains source/version locators; source-content and serialized-envelope budgets are explicitly separate.
- [x] Paired equal-budget facet coverage and omission analysis, no integrity regressions. Completed OPEN controls and negative alternatives are recorded below; no independent-holdout promotion follows.
- [ ] Explicit empty/insufficient candidates; no runtime gold-label dependence.

- [ ] Selected-pack source chain and assessed noise share are measured; context artifacts permit reproducible later NAG experiments; no gold-aware runtime selection.

- [ ] Residual candidate vs selector losses measured; fixed-budget gain, provenance and cost reported without runtime gold or silent budget expansion.

- [ ] Selected-context strict precision, redundancy/irrelevance and constraint/fact coverage measured separately from raw retrieval using calibrated judge; context budget and source links preserved; no new runtime judge dependency.

## N. Documentation / Migration / Compatibility / Rollback

Version selection policy and preserve raw retrieval output; disable policy to use approved rank-order baseline.

## O. Mandatory Completion Checklist

- [x] Reinspect source and dependencies; record reused owners and amended scope if needed.
- [x] Run applicable offline unit, contract, security, failure and retrieval regression checks; two database-dependent checks are skipped and no model/provider run is claimed.
- [x] Link actual commands and evidence, including blocked/unrun gates and limitations.
- [x] Verify immutable profile compatibility, data preservation and rollback; no new policy activated.
- [ ] Record changed paths and implementation commit; mark COMPLETE only with evidence for applicable task gates.


## QUALITY-001 failure-localization evidence

QUALITY-001 OPEN V2 handoff (2026-11-25): the captured fixed 2048-token ranked prefix loses an otherwise available candidate facet on 12 baseline and 12 selected questions. All required facts survive the final context for 225/228 of 261 answerable cases. These overlap candidate/structural/ranking losses and must not be added as disjoint failure totals. Use captured selected_chunk_ids, source ranges and token costs to benchmark a bounded selector without label-aware runtime selection.

Evidence: [V2 report](../evidence/quality-2026-11-25/report.md). Raw per-query IDs, locators, alternative sets and next probes remain in the ignored existing V2 run; sanitized counts are in metrics.json → failure_localization.
## QUALITY-001 UI completion evidence — 2026-11-26

Matched UI pair fixed 2048-token ranked source-content prefix: all facets retained on 226 → 240/261; complete top10 but incomplete final context on 6 → 6. Preserve actual chunk sizes/projection provenance and paired regressions. This is source coverage, not semantic sufficiency, and does not authorize label-aware runtime selection.

Evidence: [completed UI comparison](../evidence/quality-2026-11-25/report.md); metrics.json → ui_completion. Raw case details remain ignored locally.

## QUALITY-001 source-fidelity handoff — 2026-11-26

After-cleanup pack retains 616/657 required-facet observations; 31 absent in top10 and 10 lost at prefix selection. Semantic UI inspection found readiness qualification partial, governing-lines history absent, and Bingley annual income absent despite near-topic monetary values. These are missing support, not fabricated source bytes.

Evidence: [completed bounded source-fidelity assessment](../evidence/quality-2026-11-25/report.md); metrics.json → source_fidelity. This handoff does not implement or qualify this owner task.

## Bounded selection implementation and negative OPEN results — 2026-11-29

[Actual report and reproduction](../evidence/context-selection-2026-11-29/report.md) · [Sanitized metrics](../evidence/context-selection-2026-11-29/metrics.json).

Implemented `apps/workbench/retrieval/context_selection.py` and adjacent regression tests, adapting the pinned Enterprise exact same-occurrence containment guard and bounded pack construction. The existing protected `rag_quality.ranking.context_selection_replay` reuses frozen candidate verification, local tokenization, original-span scoring and family-clustered statistics. Both source-only and actual serialized budgets are enforced; every candidate has a machine-readable decision and exact selected source locators/payload are retained locally. No API/profile/default caller activation, new model execution or corpus mutation.

Across 306 OPEN variants (261 answerable, 45 no-answer), the 10-item source-only controls remain 240/261 at 2,048 and 246/261 at 4,096; skip-overflow and containment have zero gains or losses in complete contexts. Full serialized controls are 223/261 and 242/261 respectively, exposing the previously uncounted provenance/envelope overhead. A separate 20-item source-only replay also remains 246/261 at 4,096 while greedy fill increases unjudged selected occurrences and consumes more tokens. Top-50 candidate ceiling is 255/261. The simple alternatives are not promoted; do not claim that larger/fuller context resolved the retrieval objective. LIT-020 and all language/domain cohorts retain explicit per-facet stage diagnostics.

The selector now has 25 passing focused tests after independent review corrected exact containment to match the child's relative source interval, rather than equal text elsewhere in the same parent. All 63 initial scoped retrieval tests passed with two configured database skips; those historical results and all matched experiment artifacts remain unchanged. Ruff, formatting and mypy passed for the correction. Holdout admission and calibrated semantic/answer gates remain unrun; `tasks/quality/holdout` is absent and no sealed labels were inspected. These are concrete remaining evidence dependencies, not a reason to reimplement already completed MAF or Activity/Spend work.

### Additional source-diversity experiment and requirement coverage — 2026-11-29

[Full matched report and section 7 coverage audit](../evidence/context-selection-2026-11-29/source-diversity-report.md) · [Sanitized metrics](../evidence/context-selection-2026-11-29/source-diversity-metrics.json).

Label-free candidate diagnostics found 71/306 single-source baseline packs despite multiple candidate sources in every top-50 pool. One additive deterministic source round-robin experiment froze all 2,448 packs across 306 OPEN queries before independent fact scoring, reusing the unchanged pure selector and existing capture/coverage/statistics owners. More source diversity reduced complete contexts: source-content 2,048/4,096 controls 240/246 became 190/217 of 261; actual serialized-envelope controls 223/242 became 172/197. At 4,096 source tokens, mean selected sources rose 2.18→6.02, with three gained and 32 lost complete-context variants; the paired family-clustered 95% interval is −18.39 to −4.21 percentage points. This policy is NO-GO and is not activated. All new and historical controls preserve exact source bytes, locators, budget units and artifact lineage; no provider/model/database/holdout activity occurred.

The original 18 arms cover packing/containment parameters, not all requested retrieval behavior. Their historical coverage snapshot predates the subsequent query-clause, lexical/fusion, marginal-ranking and neighbor implementations below. Those later seams do not establish semantic marginal information, qualified multilingual semantic analysis or targeted sufficiency retrieval. Offline facet scoring is not runtime access to gold. A later source audit found and independently authenticated the existing local R2/ANSWER delivery; the earlier missing-holdout finding was an incorrect path finding, not evidence that the data did not exist. Its source/family/digest checks and actual policy-frozen execution belong to DATASET-001.

### Subsequent complementary retrieval and indexed-neighbor evidence — 2026-11-29

[Controlled experiment report](../evidence/context-selection-2026-11-29/complementary-retrieval-report.md) · [Neighbor metrics](../evidence/context-selection-2026-11-29/neighbor-pool-metrics.json).

The earlier list is historical: bounded explicit query decomposition, native RRF and whole indexed-neighbor seams are now implemented and tested, while their production integration and semantic qualification remain open. The full 306-query neighbor comparison freezes Dense25 anchors plus up to 25 unique immediate same-source/version/profile occurrences, keeping the same 50-candidate ceiling. It recovers three of nine Dense50-missing facet observations but loses six other observations: 648→645/657 retained facets, with complete candidate ceiling unchanged at 255/261. Anchors-first ten-item contexts remain byte-identical (source-token 240/246, serialized-token 223/242 complete at 2,048/4,096); pool expansion alone therefore does not improve the selected evidence.

Candidate origin is explicitly `source_neighbor`, with exact parent rank and direction; no new cosine/native retrieval score is invented. Unindexed originals, other workspace/generation/version/profile data and block-local native PDF coordinates cannot expand anchors. The latter receive an explicit unsupported-coordinate decision until a separately qualified native-navigation owner exists. All 2,448 neighbor packs passed independent source/token/origin checks, and all 306 historical expansions remain exact after that conservative native-plane guard. No provider/model calls, gold-guided runtime selection or default/profile activation occurred. Parent marginal-policy and frozen local holdout work have separate evidence records; neither is implied by this experiment or the earlier absent-holdout snapshot.

### Marginal ranking and compact wire outcomes — 2026-11-29

[Marginal-ranking report](../evidence/context-selection-2026-11-29/query-marginal-report.md) records 12 matched arms and 3,672 independently verified packs. Neither declared weight consistently improves all-facet coverage: at 4,096 source tokens both remain 246/261 with paired losses; the small 2,048 serialized-token gain does not qualify a universal winner. No alternative ranking is promoted. A masked summary table was recovered additively from immutable scored packs; lost selection timings remain unavailable.

[Compact-wire report](../evidence/context-selection-2026-11-29/compact-wire-report.md) records eight matched arms and 2,448 packs, changing only wire serialization. At 2,048/4,096 serialized tokens, complete contexts improve 223→236 and 242→245/261, with 13/3 gains and no losses. Source-token controls remain 240/246. The full provenance sidecar, whole original evidence and canonical wire binding are retained. The 4,096 serialized result remains below the unchanged 95% gate. Only this independently frozen serialization factor proceeds to R2 comparison; no negative ranking/fusion/neighbor arm is silently combined with it.

### Completed frozen independent R2 comparison — 2026-11-29

[Actual report](../evidence/context-selection-2026-11-29/holdout-wire-report.md) and [metrics](../evidence/context-selection-2026-11-29/holdout-wire-metrics.json) record 630 real Dense50 queries with exact SQL-oracle agreement, 852 READY original-source chunks and 5,040 packs frozen before reference scoring. The existing holdout supplies 453 answerable variants from 151 families and 177 no-answer variants, kept separate from answerable fact coverage. Full/compact complete contexts improve 344→368 at 2,048 serialized tokens and 391→395 at 4,096, with zero paired losses. Original/indexed all-facet coverage is 453/453, candidate coverage 448/453, while compact 4,096 coverage is 87.20%: selection/budget remains the main measured loss and the unchanged 95% gate fails. No strategy is promoted or tuned on these heldout outcomes. Source-content controls remain byte-identical at 382/409. The owned database was dropped, the main database stayed unchanged and the temporarily paused owned reranker was restored. ANSWER remains a separate untouched release gate.

The subsequent [ranked-fact attribution](../evidence/context-selection-2026-11-29/ranked-fact-cutoff-metrics.json) scores the same frozen predictions without rerunning retrieval or selection. Complete known-fact coverage at ranks 1/5/10/20/50 is 259/379/415/436/448 of 453; supported fact instances are 451/636/691/720/733 of 738. All actual 4,096 serialized packs are verified subsets of their original top ten. Five variants first lose completeness in candidate retrieval, 33 at the ten-item rank cap and another 24/20 under full/compact wire budget. These disjoint stage losses isolate the cap from token packing; they do not qualify a larger cap or permit tuning on heldout labels.
