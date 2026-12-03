# TASK-RAG-OPS-001 — Cross-stage tracing, quality evaluation and operational observability

**Created:** 2026-11-23  
**Updated:** 2026-11-29
**Status:** PARTIALLY COMPLETE — runtime and agent tracing connected to a dedicated project on existing local Langfuse; broader quality/alert gates remain pending
**Priority:** P1  
**Dependencies:** INDEX-001, PROFILE-001; integrate EMBED/DENSE/ANN/HYBRID and CONTENT pipelines as qualified  , [TPM-001](TASK-RAG-TPM-001-adaptive-embedding-capacity-and-cross-project-reuse.md)
**Repository snapshot inspected:** 2fd4c4099abf98e8a38e4e00e4a45049e41d878b
**Target:** tasks/TASK-RAG-OPS-001-tracing-evaluation-and-search-quality-gates.md

## A. Title

Cross-stage tracing, quality evaluation and operational observability

## B. Context / Problem

Structured safe logs already exist, but query-time Haystack, SQL, embedding inference, RRF, evidence lookup, indexing jobs and queue workers must be tied together by a trace. Operators need answerable reasons for missing citations, low Recall@k, long-tail latency, model token cost and index readiness. Test evidence currently belongs to isolated suites; enterprise observability requires unified revisioned dashboards and non-leaking evaluation records. Never infer answer quality from latency alone.

## C. Current Repository State

**Agent operations slice (2026-11-28):** at `68109dfb7583932c293db792614d23d7b858c036`, [MAF operations.py](../apps/maf/src/agent_runtime/operations.py) and [operations_journal.py](../apps/maf/src/agent_runtime/operations_journal.py) already publish a local safe journal. [Workbench operations.py](../apps/workbench/agents/operations.py), [journal.py](../apps/workbench/agents/journal.py) and [UI-005](TASK-UI-005-agent-operations-model-selection-and-live-usage.md) consume it. There is no verified Langfuse mirror for agent physical calls. Reuse this existing event source rather than adding a second logger. Implement the narrow agent observability slice now; the broader retrieval/ingestion/ANN rollout below remains separate.

[boundary.py](../apps/workbench/api/boundary.py) already emits safe structured events and request/trace IDs; [postgres.py](../apps/workbench/postgres/postgres.py) logs database_operation duration and status; [lexical.py](../apps/workbench/retrieval/lexical.py) currently disables Haystack tracing in local use. [application.py](../apps/workbench/api/application.py) emits run_id, profile and duration for search. Existing [lexical fixture](../apps/workbench/retrieval/fixtures/lexical-evaluation.json) contains ten exact and three diagnostic queries, insufficient to evaluate multimodal enterprise quality. No full per-stage trace/quality dashboard is qualified.

**Evidence rule:** this source audit is not proof that the proposed new feature is working. Re-read code and tests at task start.

## D. Goal

Every supported Live retrieval or ingestion can be traced end-to-end with safe IDs, exact profile/index generation, resource costs and measured stages; operators can reproduce misses and detect stale indexing, model failure or source loss without reading private contents from telemetry.

## E. Scope

Instrumentation port and approved OTEL/local sink, safe span schema and bounded sampling, read-only health/capability dashboards, corpus/profile versioned RAG evaluations, model tokens/queue/GPU/DB cost metrics, alerts, operator runbook and regression tests.

## F. Non-Goals

No external collector dependency for API readiness, no full text/embedding/asset trace dumps, no invented LLM groundedness score, no requirement to train a judge model, no replacing existing API logs.

## G. Architecture / Boundaries

Application emits domain-safe StageEvent, adapter exports it to OTEL collector or local sink; no SDK in domain. Trace/run/job IDs propagate across API, Haystack, PostgreSQL and workers. Tracing failure drops bounded optional telemetry rather than breaking query; quality eval runner is separate from Live request.

Provider neutrality and source/tenant ownership are mandatory. Do not create empty Manager/Factory wrappers without demonstrated need.

## H. Contracts / Interfaces / Data Model

Span{trace_id,run_id?,job_id?,workspace_hash,source_version?,profile_id/revision,index_generation,stage,status,error_code,duration_ms,chunk_count?,token_count?,model_revision?}; metrics histograms request p50/p95/p99, exact/ANN retrieval, model tokens/s, queue lag, embedding coverage, failed evidence, migration state. Evaluation{corpus_revision,queries,ground_truth,format,language,profile,hit@5,MRR@10,nDCG if labels,source_citation_accuracy,sample_count,failures}. No default raw input/output capture.

## I. Repository Files / Components Impacted

CREATE apps/workbench/observability/tracing.py, apps/workbench/observability/tests/test_observability_redaction.py and apps/workbench/evaluation/tests/test_rag_evaluation.py, docs-website/docs/architecture/rag-observability.md after approval. MODIFY [boundary.py](../apps/workbench/api/boundary.py), [lexical.py](../apps/workbench/retrieval/lexical.py), [postgres.py](../apps/workbench/postgres/postgres.py) and qualifying new components through one port. Reuse tasks/evidence and existing logs, do not modify Haystack framework internals.

MUST NOT modify historical migration 0001/0002, framework haystack/ or unrelated Preview/validator implementations as a shortcut.

### I.1. Verified implementation map, symbol ownership and test references

| Existing real source file | Role / reason to reuse |
| --- | --- |
| [`apps/workbench/api/boundary.py`](../apps/workbench/api/boundary.py) | request_meta and log_event safe correlation |
| [`apps/workbench/postgres/postgres.py`](../apps/workbench/postgres/postgres.py) | database_operation duration, outcome, workspace_id, trace_id |
| [`apps/workbench/api/application.py`](../apps/workbench/api/application.py) | run_id and search_completed status |
| [`apps/workbench/retrieval/lexical.py`](../apps/workbench/retrieval/lexical.py) | actual lexical stage, bounded candidate rank/score observations and inherited profile/generation correlation |
| [`apps/workbench/api/tests/test_http_contract.py`](../apps/workbench/api/tests/test_http_contract.py) | request/error correlation and safe envelope |
| [`apps/workbench/api/tests/test_lexical_routes.py`](../apps/workbench/api/tests/test_lexical_routes.py) | verified score/latency cases |
| [`apps/workbench/api/tests/test_ingestion_stability.py`](../apps/workbench/api/tests/test_ingestion_stability.py) | job/error paths |
| [`docs-website/docs/tasks/RAG_Live_Lexical_Acceptance_2026-11-22.md`](../docs-website/docs/tasks/RAG_Live_Lexical_Acceptance_2026-11-22.md) | historical complete lexical evaluation, not an enterprise p95 SLO |

**Related project (pinned source snapshot) for design/test comparison, never a blind code transplant:** [`tasks/TASK-M39-030-embedding-TPM-smoothing-audit.md`](https://github.com/VibeInAMajor/enterprise-ai-development-pipeline/blob/955fd049949d3fc462d555be14774e4b255aa15c/tasks/TASK-M39-030-embedding-TPM-smoothing-audit.md); [`tools/qualification/embedding_smoothing_report.py`](https://github.com/VibeInAMajor/enterprise-ai-development-pipeline/blob/955fd049949d3fc462d555be14774e4b255aa15c/tools/qualification/embedding_smoothing_report.py); [license](https://github.com/VibeInAMajor/enterprise-ai-development-pipeline/blob/955fd049949d3fc462d555be14774e4b255aa15c/LICENSE.md).

## J. Implementation Requirements — ordered blueprint

### Executed query and context decision trace — 2026-11-29

The source-neutral query/fusion/context experiment now has executable owners, so instrument those actual boundaries through the existing recorder rather than adding empty stage labels. `retrieval/context_pipeline.py` composes the existing decomposition, fusion and packing owners; the held-out runner invokes it at actual selection time, while generation consumes already frozen packs without claiming a fresh selection. Finite `StageDecision` metadata records scoped query/clause hashes, explicit heuristic language evidence or unknown, native input/output ranks, selected/excluded reasons and exact declared budget/remaining capacity. It never exports query/source text, uses no second accounting system and cannot change selected bytes. Public search/profile activation remains subject to the existing quality gates. Existing `StageEvent` positional parameters and legacy non-decision OTLP payloads stay compatible.

Before the fresh R2 run starts, extend only diagnostic metadata: retain the actual prior/projected serialized counts already measured by serialized-budget selection and their signed non-additive delta. Prefix-stopped, item-limited and contained candidates have no measured trial wire; source-budget decisions explicitly report that serialized trial cost is not applicable. A true containment decision retains its scoped target hash. Fusion emits at most fifty candidate children, including output-cap exclusions, with bounded native query/plane/rank/score signals, duplicate counts and one actual best-rank contribution per plane. Typed native signals use a versioned canonical JSON scalar in OTLP, without raw query/source IDs. Archive the prior codec/wrapper/trace source and prove unchanged selected IDs/order/wire/catalogue before declaring the additive tracing revision; no heldout scores inform this amendment.

Actual generated-answer experiments also require category-level usage and canonical cost readback. Reuse the existing `AgentCall` validation, operations normalization and safe journal metadata projection for physical generation observations. Store only the projected hashed/scalar metadata in stage records, never the raw call/model/response identifiers. Existing journal-only 0.4.3 cache compatibility remains at that wrapper. Optional generation observations carry recorded input/output/reasoning/cache categories and exact or unavailable cost, without a new pricing calculation or financial ledger. Complete and archive the running R2 before extending its frozen runtime event source; the generator's separately admitted deployment binds the new diagnostic revision.

Observed implementation evidence: [six actual generation observations](evidence/semantic-review-improvements-2026-11-29/generation-collector-readback.json) match all 40 native/canonical metadata fields per observation and USD 0.07119310 generation cost, with no raw input/output or duplicated accounting. These are real useful calls over frozen contexts, not another retrieval execution. The collector verifier makes zero provider calls and zero writes. Separate source review retains an exact-unit generation failure and an originals-only excerpt coverage limitation; successful telemetry cannot qualify answer correctness.

### Current improvement audit — 2026-11-29

At `cde6cdd`, runtime trace composition, the terminal agent journal mirror, scoped cache/accounting measurements and the Activity/Spend UI already exist. The actual local collector connection is proven in the runtime-Langfuse report; do not reimplement or relabel that work. The active authorized Semantic Review remains the only owner of useful paid calls and its financial ledger.

Confirmed observability gaps to close in the existing owners: nested cache eligibility/composition/quota observations are decoded but not inspectable in Activity; exact per-call cache savings have no authoritative run aggregate or coverage; contradictory nested savings can pass projection without reconciliation to their own recorded cost. Extend `AgentRunItem` additively, sum canonical Decimal observations once per physical call, preserve unknowns/negative savings and old-journal compatibility, and reject contradictory supplementary accounting. Reuse Enterprise's observed-groups pattern, not its pricing engine. New diagnostics stay collapsed, retain the operator's removed-field decisions and equal-height geometry. Verify actual collector correlation/accounting read-only against existing useful terminal runs; no paid observability smoke or cursor reset. Retrieval selection decisions are owned by EVIDENCE-002, reusable evaluation identity/ledger by DATASET-002, runtime/cache policy by MAF-002. Broader quality/holdout/alert gates remain explicit rather than inferred from collector availability.

Regression assertions rechecked at the same revision: the capability schema already includes `upload_folders=false`, the qualified Markdown descriptor is explicitly `raw-markdown-r3`, and `reranking/local_reranker.py` is the existing HTTP adapter. Correct their stale test expectations with an exact revision and exact adapter-path permission. No production capability, import permission outside that adapter, parser qualification or quality threshold changes.

1. J1 — Freeze current log schema and trace ID propagation; document SQL, HTTP, model and UI timelines without exposing PII. Mark each existing measured stage and missing metrics.
2. J2 — Add bounded low-cardinality span taxonomy to API, ingestion, embedding, vector/ANN, hybrid, evidence and queue operations. Redact untrusted fields and guard log size; fail open for telemetry outage but never disable authorization.
3. J3 — Implement optional OTEL adapter and local sink with batching, bounded queue/backpressure and retention; tests inject exporter failure/slow subscriber and verify request not blocked.
4. J4 — Build evaluation runner for indexed corpus+profile generations; freeze labels, include misses and errors, compute source-hit@5/10, MRR, evidence/page accuracy, ANN recall vs exact and per-format/paraphrase cohorts.
5. J5 — Configure alerts for generation drift, incomplete embeddings, failed OCR, stale jobs, 503/504, p95 regression, cross-workspace denial anomalies and missing original evidence. Include precise runbooks and ownership.
6. J6 — Benchmark 100+ label-backed queries at multiple corpus sizes; record p50/p95, token/cost budgets, data retention and exporter load, and ensure Preview fake timings never enter Live observations.

### J7–J13. Concrete implementation handoff and component changes

**J7.** Inventory current trace IDs, safe log payloads and where `disable_tracing()` is called. Define tracing port that does not modify Haystack core or log secrets.

**J8.** Create standardized stage names for source parse/chunk, embedding capacity reserve/send/finish, vector upsert, lexical, query model, ANN, RRF and evidence with bounded trace fields.

**J9.** Import [TPM-001](TASK-RAG-TPM-001-adaptive-embedding-capacity-and-cross-project-reuse.md) eligible-window metrics including target=0.92/hard=0.95, source-starved/not-measurable, estimated/reserved/actual or proxy separately.

**J10.** Add local OpenTelemetry-compatible adapter behind app-owned port, export asynchronous bounded records, with overload/drop counters and fail-nonblocking semantics.

**J11.** Create reproducible evaluation manifests pinned to corpus/index/profile generations: exact term, paraphrase, evidence source/page/crop, code symbol, table numeric accuracy.

**J12.** Alert on stale embeddings, inconsistent index generation, unknown provider usage, 429/503/504, high p95 queue wait, missing asset and tenant authorization anomalies.

**J13.** Run ≥100 real labeled queries and safe logs adversarial tests; include all errors in denominators, copy only historical local records as baseline not new PASS.

**Cross-cutting constraints:** One shared capacity authority [TPM-001](TASK-RAG-TPM-001-adaptive-embedding-capacity-and-cross-project-reuse.md) enforces 0.92 desired and 0.95 hard; separate workers cannot bypass it.

### Metric evidence integration (not a new service prerequisite) — 2026-11-26

Reuse existing evaluation artifact owners for metric schema/version, clean/stress runs, source fidelity, chain consistency, calibration, noise, drift and correction window as defined in [quality/content plan](quality/RAG_QUALITY_AND_CONTENT_UNDERSTANDING_PLAN_2026-11-26.md). Consume aggregate counts and trace IDs from existing owners; do not build a competing evaluator, require OTEL for local metrics, log gold/raw prompts or infer production traffic from local probes. Optional alerts only after real drift/freshness baselines, with explicit thresholds and owner. Generation-dependent metrics remain NOT_EVALUATED until qualified.

### Agent observability reuse — immediate narrow slice

Adapt the donor [maf_diagnostics.py](https://github.com/VibeInAMajor/enterprise-ai-development-pipeline/blob/955fd049949d3fc462d555be14774e4b255aa15c/webapp/observability/maf_diagnostics.py) and [maf_langfuse.py](https://github.com/VibeInAMajor/enterprise-ai-development-pipeline/blob/955fd049949d3fc462d555be14774e4b255aa15c/webapp/observability/maf_langfuse.py) patterns. Consume existing versioned safe journal records (run/case/physical call IDs, timestamps, outcome, model, usage, cache, cost, safe diagnostic code). MAF-002 and UI-005 own event production and local operations. Publish an optional Langfuse/OTel-compatible mirror using one trace/run and one generation per real physical call; checkpoint reuse or rejected pre-egress attempts are not provider generations. Use stable IDs and bounded cursor/deduplication across replay; do not mirror raw input/output, source data, hidden reasoning or credentials, or double-export SDK spans. Cost and usage remain sourced from the canonical local accounting; exporter errors must not affect paid work, local journal or readiness. No new mandatory server/collector, no automatic deployment, no paid smoke or model qualification. When no approved collector is configured, verify adapter behavior offline and report export disabled; real telemetry is observed only on an authorized useful run. Keep the local Agents UI functional independently.

**File map:** REUSE [apps/workbench/observability/events.py](../apps/workbench/observability/events.py), [apps/maf/src/agent_runtime/operations.py](../apps/maf/src/agent_runtime/operations.py), [operations_journal.py](../apps/maf/src/agent_runtime/operations_journal.py), [apps/workbench/agents/journal.py](../apps/workbench/agents/journal.py) and existing safe read projection. ADD `apps/workbench/observability/agent_trace_export.py` and `apps/workbench/observability/tests/test_agent_trace_export.py` if no equivalent exporter exists at implementation; reuse the existing trace adapter owner otherwise. EDIT [apps/workbench/api/README.md](../apps/workbench/api/README.md) and optional approved adapter/configuration composition only as required; use secret references outside Git. Do not import MAF into Workbench or change provider calls. Test bounded export, duplicate events, failed calls with usage, redaction, unavailable collector and restart/cursor recovery. Record this slice's evidence separately; it does not complete broader OPS-001, and is not a prerequisite to DATASET-002.

#### Implementation decision — 2026-11-28

The user authorized implementation with collaborating agents. The current source has no equivalent mirror. Reuse the existing journal reader and canonical run projection; expose that projection from its existing owner rather than reproduce usage validation. Add a separate opt-in polling process in `observability/agent_trace_worker.py`, with a bounded batch, single-writer lock and atomic destination-bound cursor. Neither API startup nor paid work waits for this process. No deployment or model calls are part of this slice.

Export complete terminal runs as immutable OTLP spans: one root trace and one generation per canonical physical call. Active runs remain visible locally until terminal, avoiding repeated mutable span updates. Cursor advancement follows collector acknowledgement; ambiguous transport failures or a crash between acknowledgement and cursor replacement can replay stable span IDs. This is at-least-once delivery, not a remote exactly-once guarantee. Unknown usage/cost stays unknown; canonical estimated charges and their kind remain metadata and never become collector-inferred billing. Hash arbitrary journal identifiers before egress, retaining finite enums and measured numeric fields. Explicit destination and credential configuration is mandatory; absent configuration is disabled. Live collector verification remains NOT TESTED unless an approved useful run is available.

## K. Security / Governance / Observability

### Active-run closed-observation amendment — 2026-11-29

Actual useful cache-measurement calls exposed a current diagnostic gap: their parent evaluation run was still active, so the original terminal-only mirror deferred completed provider observations indefinitely. Extend only `agent_trace_export.py` / `agent_trace_worker.py`, reusing canonical `project_run_events`, the current collector adapter, file lock, bounded batch and source/destination-bound cursor. Do not invent spans for future retrieval workflows or fabricate a finished run.

`--include-active` (standalone default false; optional `WORKBENCH_AGENT_TRACE_INCREMENTAL=1`) explicitly selects immutable closed-event delivery. The configured checkout trace worker passes the flag on every launch. New active runs persist per-run `closed-events/v1` ownership before the first potentially ambiguous send; canonical committed-event/count and acknowledged span-prefix hashes are verified on every append/restart. The root is appended only after actual durable `run_finished`. Pending/unknown sends and partial journal lines remain non-generations; canonical physical calls retain their existing safe IDs, usage, cost, cache and failure projection. No journal, checkpoint, financial ledger or legacy terminal cursor record is rewritten or reset. Partial/permanent acknowledgements retain quarantine and the unchanged offset; disabling active delivery pauses unfinished runs and keeps the same policy for their later terminal closure.

- [x] Active closed observations, real terminal root, restart/no duplicate acknowledged generations, incomplete tail/pending suppression, canonical event-prefix mutation/truncation, span-projection mutation, ambiguous first send, permanent failure, unchanged historical cursor and disabled controls verified offline.
- [x] Focused exporter suite: **65 passed**; configured backend mypy: **176 source files**; `start.ps1` parser passed. Prefix/cursor/export failures expose finite reason codes and hashed run identity; sentinel regression confirms no raw history or exception leaks. No model invocation was performed by this implementation.
- [x] [Actual active-run collector readback](evidence/semantic-review-improvements-2026-11-29/active-collector-readback.json) verified **8/8 closed observations**, **2/2 physical generations**, canonical v3 cache/usage/accounting and USD 0.01153614 estimated cost, with no missing/unexpected/duplicate IDs or raw input/output. No root was fabricated and no additional provider call was required.

The worker also reported one preserved historical 0.4.0 terminal conflict: 54 supplementary-accounting projections changed (52 inconsistent savings, two model mismatches). A read-only original-source reconstruction exactly matched the existing 1,635-span cursor fingerprint and confirmed unchanged canonical cost. Keep that cursor and journal unchanged, disclose `TRACE_TERMINAL_CHANGED`, and allow unrelated valid runs to progress; no reset, blind replay or historical repricing follows.

### Bounded implemented retrieval diagnostics — 2026-11-29

The current lexical/exact Dense paths expose native returned ranks/scores but previously traced only counts and timing. Extend the existing `StageEvent`/`StageSpan` with optional finite retrieval strategy/filter/reason and bounded rank/score/hash fields; use one shared `retrieval/diagnostics.py` helper at the existing lexical/vector boundaries. Emit at most 50 candidate children within the same workspace/profile/generation trace. Original and returned ranks remain identical until a qualified reranker actually executes. Native score kinds stay explicit, candidate IDs are workspace-scoped hashes, and actual workspace/active-version filtering is recorded without query/source/ID payloads. The parent retains actual total count/duration and a finite diagnostic-cap/failure reason. No new stage taxonomy, store, evaluator, model call, HTTP DTO or agent-journal/cursor schema is needed.

Nine focused regressions cover cap, privacy, native scores, invalid finite/rank boundaries, workspace separation, optional observer failure, actual lexical/vector component wiring, and the existing OTLP adapter. Those plus runtime-tracing and Dense HTTP checks pass **35 tests**; configured Ruff/format and strict mypy pass for **178 files**. Independent review passes all nine new cases. Final compatibility review moved optional fields after the existing positional `schema_version`; an actual legacy positional-constructor regression plus runtime/candidate checks pass **20 tests**.

[Actual Live lexical collector readback](evidence/semantic-review-improvements-2026-11-29/retrieval-collector-readback.json) verified ten observations containing all three returned-candidate children. Original/returned ranks 1–3, native score/type and workspace-scoped candidate hashes match the preserved HTTP comparison exactly. Parent/workspace/profile/revision and observed generation links match; HTTP does not expose the lexical generation, so that distinction remains explicit. Raw query/source/identifier content and input/output are absent. The bounded exact-trace Langfuse CLI verifier performed zero writes, searches or provider calls. This proves diagnostic propagation, not retrieval-quality improvement.

Historical terminal-only design and connection evidence above remain dated producer records. Current operator behavior and rollback are documented in [RAG observability](../docs-website/docs/architecture/rag-observability.md).

Use server-derived WorkspaceContext and FORCE RLS across all source, asset and index paths. Keep private source bytes, vectors, prompts, credentials, user identifiers and arbitrary URLs out of logs and public evidence. Treat source/model text as untrusted data. Enforce bounded CPU/GPU/DB/network requests, cancellation, timeout, retention, auditing and safe error codes with trace/job/run IDs. Test cross-workspace and provider outage negative cases.

## L. Testing / Evaluation / Runtime Verification

Trace propagation concurrency and cancellation, logs with secret-bearing filenames/queries/URLs, OTel exporter down, metrics cardinality bounds, 100+ gold real query labels with all misses, p95 histogram validity, data generation mismatch, SOURCE RLS, fail-safe alerting and correlation to API 503 errors. Real vs mock evidence separated.

Execute existing Hatch workbench-api:check/test/types, explicit disposable PostgreSQL integration; when UI changes run npm typecheck/test/build and Preview/validator smoke. Attach real command outcomes and mark unrun tests NOT TESTED.

### L.1. Task-specific reproducible test vectors

- [ ] Trace ID propagation API→SQL→embedding queue→provider→generation publication, cancellation and cross-tenant separation.
- [ ] No raw text/embeddings/credentials/asset bytes in logs under malicious input, OTel exporter down not fatal.
- [ ] Eligible TPM 60s distributions, provider/proxy evidence and p95 interactive query under saturated ingest.

Capture actual executed Hatch/SQL/browser commands, source and model/index SHA, actual traces, regression suite results, and failure reason codes in a test evidence artifact. If a provider is missing, mark NOT TESTED or BLOCKED, not PASS.

## M. Acceptance Criteria

- [x] Immediate agent slice: optional safe trace mirror reuses existing journal, correlates exactly one physical generation per actual call in a durably terminal run, preserves cache/cost/error metadata and survives disabled/unavailable exporter without duplicate local accounting. Offline tests and usage documentation pass. Actual collector connection and checkpoint-only journal export are now verified under the user's later authorization; physical paid-generation mapping remains offline-tested without new paid calls. See the historical [slice evidence](evidence/agent-trace-export-2026-11-28/report.md) and subsequent [actual connection evidence](evidence/runtime-langfuse-2026-11-28/report.md).


- [ ] Trace/run/job IDs join SQL, model, retrieval and evidence stages when implemented
- [ ] Raw text/images/DSNs/tokens do not appear in default logs under adversarial tests
- [ ] Exporter failures never block healthy retrieval or source publishing
- [ ] 100+ labeled cases with immutable profile/generation and all failures recorded
- [ ] Per-format/lang retrieval quality and ANN exact-vs-approx regression visible
- [ ] Embedding coverage, backlog, cost and p95 metrics use real samples
- [ ] Alert and incident runbook for stale generation and missing original evidence
- [ ] Legacy lexical, ingestion and UI smoke unchanged

- [ ] Local report consumes versioned metric evidence and actual stage timestamps, with explicit missing metrics; no new telemetry dependency required for current quality.

## N. Documentation / Migration / Compatibility / Rollback

Opt-in adapters, local safe logs remain on errors, no remote telemetry default. Publish retention and security access controls before production. Disable exporter on performance/privacy regression without changing source, vector or index revisions.

## O. Mandatory Completion Checklist

- [x] Reinspect current source and completed tasks.
- [x] Confirm API/schema/architecture owners and no duplicated services.
- [x] Error/status/authorization contracts validated and documented for the immediate agent slice.
- [x] Original source/version and all relevant profiles preserved.
- [ ] Negative, stress/restart/recovery and security tests actually executed.
- [ ] Real metrics/cost/quality or source-evidence fidelity recorded.
- [ ] CI/Hatch/frontend regression gates passed with logs.
- [x] New capabilities reflect true current readiness, not planned behavior; no API capability is enabled by export.
- [x] Safe non-destructive rollback and operator actions documented for the optional mirror.
- [ ] Mark COMPLETE only with linked evidence proving acceptance criteria.

### Immediate slice outcome — 2026-11-28

The implementation and independent test/privacy review used three collaborating agents. Canonical `project_run_events` remains in `agents/operations.py`; only its visibility changed. Existing `AgentJournal` validates input and supplies a hashed source identity. The exporter uses current Langfuse v4 OTLP/HTTP JSON, never the donor's full-body diagnostics. The detached worker uses bounded batches, source/destination-bound checkpoints, a single-writer lock and permanent quarantine for partial/permanent collector rejection. Transient failures back off without touching provider work. There are no new dependencies, SQL migrations, paid calls, UI changes or automatic deployment.

Final focused agent/export tests, broader regression results, baseline discrepancies and exact commands belong to the linked evidence. Broad tracing, 100+ retrieval labels, RAG metric consumption, alerts, real collector delivery, production retention and exporter-load qualification remain pending. Active/unterminated runs remain local; costs are exact canonical metadata rather than a second collector billing ledger; remote delivery is at least once and can duplicate after an ambiguous send or acknowledgement/checkpoint crash window. These are intentional disclosed boundaries, not completed broader OPS gates.

### Authorized runtime collector integration — 2026-11-28

The user explicitly requested actual integration with the existing local Langfuse instance used by another project, with a new container only if reuse is impossible. Reuse the healthy local instance and create an isolated RAG project through supported administration where possible. Store only local ignored secret configuration, and leave the other application's project, data and service intact. Verify actual telemetry on useful local search, without paid model calls or a 100-query benchmark. The benchmark is held while this connection is delivered; no quality gate is weakened or marked complete.

Implement the app-owned `observability/tracing.py` port and asynchronous bounded recorder, optional current OTLP transport, per-app context propagation through HTTP, Haystack, PostgreSQL and implemented ingestion/model boundaries. Keep raw content tracing disabled. Extend the actual runtime composition and launcher so the approved local configuration survives restart. Collector/configuration failures must preserve local observability and API readiness. Add configuration and context/concurrency/slow-exporter/redaction tests, and separately record actual project/trace evidence. Future unqualified ANN, hybrid, OCR and visual-evidence stages remain NOT_EVALUATED.

**Observed collector contract discrepancy:** actual local Langfuse 4.59.0 accepted a real seven-stage SQL search and a 47-record checkpoint-only agent batch, but returned a nonstandard HTTP 200 queue-job acknowledgement that the strict documented OTLP response parser quarantined. The pinned collector source must define any narrowly supported compatibility response; do not accept arbitrary JSON, weaken partial-rejection handling or print the response (it can include authentication metadata). Add explicit positive/negative parser tests. The already accepted batch must be reconciled against remote stable span IDs before advancing its frozen local cursor; never reset/replay it blindly.

**Connection delivered:** [RAG Workbench](http://127.0.0.1:3000/project/cmx0r7bb20003qu4ycfgqkmuj) is separate from the existing application's project on the same healthy collector. Approved local secret configuration is ignored by Git. The final production API search after restart has seven remotely verified successful observations, and the independent mirror has zero failures/quarantines. Strict compatibility for the pinned 4.59 queue acknowledgement was tested; the accepted 47-record agent batch was reconciled under its cursor lock against every remote ID/type/parent/timestamp/canonical metadata field, without a reset or resend. See [actual connection evidence](evidence/runtime-langfuse-2026-11-28/report.md). No 100-query benchmark or paid model calls were performed during connection work.
