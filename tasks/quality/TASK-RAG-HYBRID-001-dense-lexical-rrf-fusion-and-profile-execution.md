# TASK-RAG-HYBRID-001 — Live hybrid retrieval combining genuine lexical and dense ranks with explicit RRF

**Created:** 2026-11-23  
**Updated:** 2026-11-29

**Status:** PARTIAL — bounded query/fusion engineering and frozen OPEN experiments complete; tested OR/RRF/clause alternatives are NO-GO. Live hybrid profile and independent quality qualification remain unimplemented.
**Priority:** P0 — retrieval quality before scalability  
**Dependencies:** [DENSE-001](../../tasks/completed/TASK-RAG-DENSE-001-live-dense-retrieval-and-exact-cosine-baseline.md), completed PROFILE-001/INDEX-001; [DATASET-001](TASK-RAG-DATASET-001-independent-evidence-gold-set.md) reviewed tuning corpus and [QUALITY-001](TASK-RAG-QUALITY-001-current-stack-evidence-retrieval-optimization.md) baseline; valid [TPM-001](../../tasks/TASK-RAG-TPM-001-adaptive-embedding-capacity-and-cross-project-reuse.md) local admission. BM25-002 and ANN are NOT prerequisites.  
**Repository snapshot inspected:** d6cba6580e308fbb37266b779dce5b6880309a44  
**Target:** tasks/quality/TASK-RAG-HYBRID-001-dense-lexical-rrf-fusion-and-profile-execution.md

## A. Title

Live hybrid retrieval combining genuine lexical and dense ranks with explicit RRF

## B. Context / Problem

Dense semantic retrieval and lexical exact term recall have complementary failure cases. We need a bounded, testable combined profile that invokes both sources against a consistent workspace/index generation and uses Reciprocal Rank Fusion rather than mixing incomparable raw ts_rank_cd and cosine distance. Existing Haystack has DocumentJoiner with RRF support but its default join mode is concatenate; configuring the wrong default would silently change ranking.

## C. Current Repository State

[PostgresPersistence](../../apps/workbench/postgres/postgres.py) now owns lexical_search_snapshot and real vector_search_snapshot over migration 0005's immutable embedding_vectors and chunk_embeddings, not nullable legacy chunks.embedding. [DenseService / QueryEmbedder](../../apps/workbench/retrieval/dense.py) executes qualified exact Dense; [ProfileDefinition](../../apps/workbench/retrieval/profile_registry.py) already defines rrf/bm25 but they are not executable merely by schema. [profiles.py](../../apps/workbench/retrieval/profiles.py), [retrieval routing](../../apps/workbench/retrieval/services.py), [projection](../../apps/workbench/api/projection.py) and [API contracts](../../apps/workbench/contracts/schemas.py) own qualification and score provenance. [actual Dense evidence](../../tasks/evidence/dense-2026-11-24/report.md) records 102 real vectors, 52 queries and independently checked exact SQL; no independent quality holdout, BM25 or Hybrid runtime claim. Current local corpus cap 10k/50 MiB remains. [DocumentJoiner](../../haystack/components/joiners/document_joiner.py) supports explicit RRF, not default concatenate. Current DenseService and lexical arm must preserve common generation; no ANN dependency.

## D. Goal

A qualified hybrid Live API returns one merged ranked result set with deterministic RRF scores and traceable component ranks, source/version/chunk provenance, no duplication and correct partial-failure policy. The profile does not claim BM25 unless BM25-002 has actually qualified.

## E. Scope

Haystack composed lexical + dense retrievers and explicitly configured RRF joiner, normalized document ID key, bounded candidate_k/top_k/rrf_k, cancellation/deadlines, stale generation rejection, selectable profile and UI, per-arm/stage timing and benchmark, consistent source/asset provenance.

## F. Non-Goals

No naive weighted summation of raw FTS scores and cosine distances, no automatic BM25 migration, no arbitrary joiner mode from UI, no global rewrite of corpus, no reranker in first gate unless independently approved.

## G. Architecture / Boundaries

FastAPI approved hybrid profile -> parallel bounded lexical/dense Haystack components -> explicit RRF (reuse Haystack DocumentJoiner with verified join_mode) -> server-side final projection. Both search arms obtain one compatible index manifest; workspace authorization remains SQL-side and local vectors not exposed to browser.

## H. Contracts / Interfaces / Data Model

HybridProfile{profile_id,profile_revision,index_generation,lexical_profile_id,dense_profile_id,embedding_revision,candidate_k_lexical,candidate_k_dense,rrf_k default 60 configurable approved,top_k,require_both_arms,timeout,score_type="rrf_score"}. RRF for unique stable chunk ID: sum_{retriever containing chunk}(1/(k+rank_i)); rank_i is 1-based. Output component_ranks with arm, rank and raw score_type, not full vectors. Define deterministic tie: fusion score desc then chunk_id asc. Default fail-closed if one required arm fails; optional explicit degraded profile must be separate and transparently labeled.

## I. Repository Files / Components Impacted

CREATE apps/workbench/retrieval/hybrid.py, apps/workbench/retrieval/tests/test_hybrid_retrieval.py, apps/workbench/api/tests/test_hybrid_routes.py; MODIFY profiles.py/registry, services.py, application.py, contracts.py, projection.py and shared UI approved matcher/template; REUSE lexical.py, dense.py, PostgresPersistence, Haystack DocumentJoiner. MUST NOT silently change existing keyword flow, DocumentJoiner defaults or raw score labels.

### I.1. Concrete implementation ownership — source reinspection 2026-11-23

| Existing file (direct link) | Symbol, contract and test reuse |
| --- | --- |
| [`haystack/components/joiners/document_joiner.py`](../../haystack/components/joiners/document_joiner.py) | DocumentJoiner default CONCATENATE; explicit RRF needed |
| [`apps/workbench/retrieval/lexical.py`](../../apps/workbench/retrieval/lexical.py) | existing Haystack lexical retriever |
| [`apps/workbench/postgres/postgres.py`](../../apps/workbench/postgres/postgres.py) | separate FTS/pgvector search paths |
| [`apps/workbench/persistence/models.py`](../../apps/workbench/persistence/models.py) | stable Chunk identity |
| [`apps/workbench/contracts/schemas.py`](../../apps/workbench/contracts/schemas.py) | profile/score version contract |
| [`apps/workbench/api/projection.py`](../../apps/workbench/api/projection.py) | actual stage timing and identifiers |
| [`apps/workbench/web/src/domain/approvedExecution.ts`](../../apps/workbench/web/src/domain/approvedExecution.ts) | only vetted graph topology executable |

**Related project, pinned actual implementation reuse:** [`query_decomposition.py`](https://github.com/VibeInAMajor/enterprise-ai-development-pipeline/blob/955fd049949d3fc462d555be14774e4b255aa15c/src/enterprise_ai_pipeline/context/query_decomposition.py), [`retrieval_fusion.py`](https://github.com/VibeInAMajor/enterprise-ai-development-pipeline/blob/955fd049949d3fc462d555be14774e4b255aa15c/src/enterprise_ai_pipeline/rag/retrieval_fusion.py) and its `tests/pipeline/test_hybrid_fusion_and_reranking.py`. The user explicitly confirmed ownership and unrestricted reuse. Adapt bounded original-query-preserving clause decomposition, best-rank-per-plane RRF, independent-query provenance and source-mismatch/order-reversal regressions; do not import the donor's Qdrant/SQLite services or repository-specific navigation routes.

**Quality-track boundary:** [implementation order](IMPLEMENTATION_ORDER.md). Keep the existing 10,000 active chunks / 50 MiB corpus envelope and per-file limits (TXT/MD/Python 1 MiB; qualified text PDF 8 MiB/32 pages). Target 100–300 small documents, 1k–5k chunks only if measured within these bounds. No ANN, large-file ingestion, OCR, new parser or enterprise authorization prerequisite for this local quality phase. Retain existing RLS, source/version/profile/generation checks, shared model admission and exact float32 oracle. Follow [AGENTS.md](../../AGENTS.md) and [docs-website/ENGINEERING.md](../../docs-website/ENGINEERING.md); reuse existing owners, provider-neutral contracts and semantic names, no task IDs in code identifiers. Reinspect actual code/tests before implementation and amend A–O before scope expansion. Use DATASET-001 reviewed tuning data and common evidence facets, equal final context token budget, predeclared paired metrics and explicit no-go. The independent final holdout is reserved for QUALITY-002; prior synthetic query counts remain minimum regression tests, not final quality qualification. No production activation based on benchmark alone.

## J. Implementation Requirements — ordered executable blueprint

### Controlled frozen OPEN experiment — 2026-11-29

The existing native AND capture is empty for all 306 natural-language questions; existing OR probes record match counts but no ranked alternative pool. Add pure bounded `query_analysis.py` and `hybrid.py` retrieval owners, preserving normal lexical/Dense execution without MAF. Obtain actual native `simple`-dictionary bounded OR ranks over the verified 634 saved chunk bodies through a parameterized read-only PostgreSQL query; do not alter any database or corpus. Freeze these ranks before source-fact scoring. Compare lexical contribution first, then explicit donor-style RRF using Dense25 + lexical25 against Dense50 at equal total candidate budget, with unchanged final-context selection/token budgets. Preserve all source/version/generation/content hashes and each plane/query rank and native score. Record finite empty/unknown states and a measured NO-GO without production activation if useful complementarity is insufficient. No paid/model calls, holdout access, new database/model dependency, MAF change or active evaluation-caller edit is authorized by this experiment.

Evaluate the bounded clause hints only as a subsequent separate matched arm: retain the original query, allocate the same total 25 lexical retrieval positions across at most eight original-plus-clause queries, and fuse with the same Dense25 arm. Keep every query-local rank and score, count only its best rank per retrieval plane, and report any loss caused by dividing the lexical budget. No translated reference, gold facet or model judgment may construct a query. Source-neighbor work, if tested, must be a separate rank/generation/provenance-bound arm rather than silently mixed into this comparison.

1. J1 — Inspect actual Haystack DocumentJoiner RRF mode and its score semantics in current library; verify joiner input socket map, Document.id provenance and rank output with controlled two-arm fixture including duplicate source/versions.
2. J2 — Build bounded Haystack Pipeline whose lexical and dense retrieval stage requests target same authorized workspace and compatible source/index generation. Snapshot inconsistency causes re-resolve or 409, never cross-version fusion.
3. J3 — Configure joiner explicitly for RRF (not concatenate) or use smallest pure, tested fusion helper if DocumentJoiner loses required provenance; document why. Deduplicate by source_version_id+chunk_id rather than by similar text/title.
4. J4 — Integrate provider/profile capabilities, normalized request and component-specific stage/timing; attach source link/evidence from CONTENT-005 when ready without making image processing a prerequisite for text hybrid.
5. J5 — Add browser approved hybrid template and test 400 bad graph, 409 stale profile, 503 missing vectors, 429 busy, 504 timeout/cancellation. Do not execute existing demo Hybrid canvas until server validates the exact supported graph.
6. J6 — Compare 30+ labeled lexical, paraphrase, source code and multi-part queries at fixed context-token budget. Record hybrid Recall@5/10 and MRR versus each arm and per-workspace p95; prioritize no material regression.

### J7–J13. Executable, file-specific implementation sequence

**J7.** Verify exact Haystack DocumentJoiner RRF mode and tested ranking semantics; explicitly set it, never rely on default concatenate.

**J8.** Compose two allowlisted retrieval arms under the same server workspace/source generation, query embedding via shared TPM-001 governor and bounded candidates.

**J9.** Deduplicate exact source_version_id/chunk_id records; incompatible generations return 409/503, never merge old and new source chunks.

**J10.** Compute RRF=Σ1/(k+rank) with declared k and deterministic ties; do not add incomparable ts_rank_cd, BM25 and cosine raw scores.

**J11.** Return `rrf_score`, source IDs, model/index/profile revisions and actual arm timing; mark degraded execution as a separate explicitly selected profile if supported.

**J12.** Map a new typed Hybrid Live graph, keeping the existing Preview demo unsupported for actual execution until server approves exact topology.

**J13.** Test 30+ gold queries, per-arm/hybrid Recall/MRR, no duplicate passages, query provider outage and indexing/interactive TPM fairness.

**Cross-task evidence boundary:** [Index/Profile/Dense/ANN/Hybrid roadmap](../RAG_INDEX_RETRIEVAL_ENTERPRISE_IMPLEMENTATION_PLAN_2026-11-23.md); [TPM-001](../TASK-RAG-TPM-001-adaptive-embedding-capacity-and-cross-project-reuse.md) is the single owner of actual 0.92/0.95 model admission, and does not turn missing model measurements into success.

### Lexical readiness and robust comparison — 2026-11-26

[LEXICAL-001](TASK-RAG-LEXICAL-001-natural-language-query-policy.md) must demonstrate useful lexical evidence before claiming a hybrid GO (current natural-query FTS yielded 0/306). If NO-GO, retain dense-only baseline and route to BM25 feasibility or dense reranking; do not integrate empty fusion as a quality improvement. Use the selected immutable lexical policy, compare per-arm incremental evidence and hard-negative results with equal budgets and preserve literal FTS baseline. [Quality/content plan](RAG_QUALITY_AND_CONTENT_UNDERSTANDING_PLAN_2026-11-26.md) defines the stress methodology; final paired adversarial gate belongs to QUALITY-002.

## K. Security / Governance / Observability

WorkspaceContext and RLS are required for every candidate and metadata lookup. No credentials, raw document text, vectors or private model responses in logs; only safe IDs, profile/generation revision, bounded counts, trace_id, stage duration and error codes. Incoming graph/config/doc text is untrusted. No outbound cloud connections or unreviewed license burden; cap memory, candidate counts and provider timeouts. Apply adversarial tests to source-version, workspace and ranking result integrity.

## L. Testing / Evaluation / Runtime Verification

Unit RRF score numeric examples, duplicate chunks, ties, missing arms, empty results, reversed score direction, source/version disambiguation, timeout, concurrent query, partial embedding coverage, 10+ classic lexical and 30+ semantic queries, UI Preview/Live distinctness and full HTTP/SQL output parity. Check RRF k monotonic and no arbitrary graph execution.

Run scoped Hatch workbench-api:check/test/types, PostgreSQL container integration tests and (if UI touched) web typecheck/test/build and existing Preview/validator smoke. Use disposable benchmark database; real measurements must be labeled separately from mocks.

### L.1. Specialized test matrix / release gate

- [ ] Execute primary owner-specific tests named in I.1 and new focused unit and disposable PostgreSQL integration tests for this stage; attach actual commands/output.
- [ ] Prove 400/404/409/429/503/504 failure/cancellation, source-version drift, tenant RLS, safe trace IDs and absence of fixture fallback.
- [ ] Compare real source/result identities with independently checked PostgreSQL response and report quality/latency sample counts; no synthetic numerical performance claims.
- [ ] Re-run workbench-api Hatch check/test/types and (if browser touched) npm typecheck/test/build, Preview/validation/Live browser regression.

## M. Acceptance Criteria

- [ ] Hybrid uses explicit RRF rather than concatenation or raw-score mixing
- [ ] Both retrieval arms operate on compatible qualified generation and same server-authorized workspace
- [ ] Fusion output has deterministic stable ranks/IDs, proper provenance and score_type rrf_score
- [ ] Missing required arm causes clearly unavailable profile, no silent FTS-only fallback
- [ ] 30+ labeled queries compare hybrid and both arms at equal evidence budget
- [ ] Corpus version and component ranks/timings recorded with every Live run
- [ ] No duplicate chunks and no mixed source versions
- [ ] Existing lexical and dense regression suites remain green

- [ ] Useful lexical GO is linked before hybrid qualification, or hybrid is explicitly deferred with dense-only alternative; raw per-arm ranks and hard-negative results recorded.

## N. Documentation / Migration / Compatibility / Rollback

Enable hybrid only as a new immutable profile, leave current lexical and exact dense paths unchanged. Disable hybrid on quality regression; preserve original scores/vectors and their generation. Future reranker is another profile stage, not a reinterpretation of RRF score.

## O. Mandatory Completion Checklist

- [ ] Source, dependency and existing tests re-inspected; blueprint updated if runtime diverged.
- [ ] Reuse current persistence, tokenizer, API and Haystack components; no duplicate storage.
- [ ] New profile semantics, failures and capability gates match exact contracts.
- [ ] Workspace, source version and index generation constraints enforced.
- [ ] Quality, performance, adversarial and restart tests actually executed.
- [ ] No misleading BM25/vector/ANN/hybrid score or capability claims.
- [ ] Migration/rollout/rollback non-destructive and operator documented.
- [ ] Real runtime evidence, commands, benchmark inputs and safe trace IDs linked.
- [ ] Changes and compatibility issues reviewed against dependent tasks.
- [ ] Mark COMPLETE only with proof of every applicable acceptance check.

**Documentation convention:** no feature is marked qualified merely because a test is described; amend A–O before any material scope expansion.


## QUALITY-001 failure-localization evidence

QUALITY-001 OPEN V2 handoff (2026-11-25): candidate-pool facet losses affect 29 baseline / 23 selected queries; earliest candidate attribution (after structural causes) affects 11/10. Eligible indexed evidence exists, but missing exact ranks beyond top ten remain UNKNOWN. Obtain only targeted top-20/50 evidence on the original pinned corpus/profile; do not replace it with current changed-corpus UI results. Historical FTS native source controls passed 10/10, while original AND questions returned zero. Per-question native lexeme/AND/subset/OR evidence is missing and current UI has no inspector. Benchmark lexical policy before fusion; no BM25/fusion quality claim follows from the controls.

Evidence: [V2 report](../evidence/quality-2026-11-25/report.md). Raw per-query IDs, locators, alternative sets and next probes remain in the ignored existing V2 run; sanitized counts are in metrics.json → failure_localization.
## QUALITY-001 UI completion evidence — 2026-11-26

The previously missing native/rank probes are now UI-executed on the original 1080-chunk corpus: generic 29 queries, code-query 23; all required facts recovered by rank 50 on 26/29 and 20/23. Exact per-facet union/singleton ranks are local; outside-top50 remains bounded unknown. Native FTS confirms AND-policy misses with zero stored-vector mismatches and 306 literal controls per phase. Previous statements that these probes are missing/no UI inspector was available are historical. This qualifies the failure diagnosis, not BM25 or fusion.

Evidence: [completed UI comparison](../evidence/quality-2026-11-25/report.md); metrics.json → ui_completion. Raw case details remain ignored locally.

## Controlled query decomposition and native RRF evidence — 2026-11-29

[Matched report](../evidence/context-selection-2026-11-29/complementary-retrieval-report.md) · [Sanitized metrics](../evidence/context-selection-2026-11-29/complementary-retrieval-metrics.json).

Adapted the actual pinned Enterprise bounded EN/RU/UK explicit-clause decomposition and best-rank-per-plane RRF semantics into the existing retrieval owner. The user's own Enterprise project is available for unrestricted reuse. Original questions, code spans, query participation, every native signal and source identity remain preserved; repeated query hints cannot manufacture extra plane votes. These are pure deterministic seams, with no profile/default activation or MAF dependency.

Actual parameterized PostgreSQL native-function capture over the verified 634-chunk frozen corpus produced nonempty OR ranks for all 306 queries; original AND remained empty for all 306. Under the same 50-position budget, Dense50 candidate completeness 255/261 fell to 252/261 for Dense25+OR25 RRF and its bounded clause variant. Neither arm recovered any of the nine Dense50-missing required-facet observations, and each lost seven previously present observations. All 4,896 context packs froze before independent scoring; every tested context budget regressed. These arms are NO-GO. Thirty-six focused query/fusion/neighbor controls and independent source/token/origin validation pass. Live hybrid execution, multilingual semantic rewrites, independent quality gates and real operational performance remain open.
