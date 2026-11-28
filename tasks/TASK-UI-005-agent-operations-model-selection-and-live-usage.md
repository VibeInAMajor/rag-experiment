# TASK-UI-005 — Agent operations, model selection and live token/cost monitoring

**Created:** 2026-11-28  
**Updated:** 2026-11-28  
**Status:** Implemented and verified locally. Actual OpenAI usage and cache behavior remain to be observed during the next authorized DATASET-002 workload.

**Priority:** P0 for visibility during the upcoming full Semantic Review  
**Repository snapshot inspected:** `397296440c196d8851b1c5f74106db20154a18f7` (file-level implementation map); initial baseline `9dbc64ac90bc523873098e11b3d19e43de79f039`  
**Dependencies:** [MAF-001](maf/TASK-MAF-001-standalone-agent-runtime.md), [MAF-002](maf/TASK-MAF-002-semantic-judge-agent.md) for configured model profiles, cache accounting and physical request evidence; existing Workbench API/UI and DATASET-002 caller.  
**Related:** [DATASET-002](quality/TASK-RAG-DATASET-002-source-grounded-ranking-judgments.md), [ANSWERABILITY-001](quality/TASK-RAG-ANSWERABILITY-001-insufficient-evidence-and-abstention.md), [OPS-001](TASK-RAG-OPS-001-tracing-evaluation-and-search-quality-gates.md).

[Verification evidence](evidence/agent-operations-qualification/report.md) · [Operator setup](../apps/workbench/api/README.md#local-agent-operations)

> **Current operator decision — 2026-11-28:** MAF-002 now completes deferred caching/accounting/diagnostics; both configured Sol models must be selectable using normal configured capability, tariff, security and budget checks. A historical or joint model PASS is no longer a selection prerequisite. Earlier qualification-gated rollout descriptions and unrun live qualification acceptance items are historical/superseded, not new requirements. Keep the original evidence without fabricating a PASS. Verify UI and integration offline, then observe actual DATASET-002 work rather than make additional paid test calls.

## A. Title

Add an Agents menu to Workbench with a real-time operations dashboard, qualified model selection, model-specific pricing, execution history and sanitized agent activity logs.

## B. Context / Problem

The standalone Semantic Judge is being prepared for the full OPEN dataset audit. Operators need to see which model actually executes each request, how much of the input is cached, how much the run has cost so far, whether a request is waiting, running or failing, and how much work remains. Existing calibration JSONL and local evaluation reports are not a live operator interface. A selectable model without server-side qualification or model-specific tariff binding could misrepresent both quality and costs.

This is an operational UI for the independent agent subsystem, not another RAG evaluator or a change to semantic verdicts. Its first registered agent is Semantic Judge; the view must accommodate further registered agents without duplicating a separate page or pricing engine per agent.

## C. Current Repository State

Static source evidence at the inspected commits; no deployed service, local ignored journal, or new live API call was inspected.

- [App.tsx](../apps/workbench/web/src/App.tsx), [workbenchLocation.ts](../apps/workbench/web/src/domain/workbenchLocation.ts) and [AppNavigation.test.tsx](../apps/workbench/web/src/AppNavigation.test.tsx) currently implement Pipelines, Documents, Runs, Configuration and Settings. No Agents page is registered. Configuration follows Runs; preserve its existing navigation and unsaved-change behavior.
- [RunsView](../apps/workbench/web/src/views/RunsView.tsx) displays search/preview session history, cleared on refresh. Reuse its table/detail/status patterns, [ServerDuration](../apps/workbench/web/src/components/ServerDuration.tsx), existing styles and accessible controls; do not mix paid agent calls with preview pipeline fixtures or make transient React state the authoritative agent history.
- [Typed API client](../apps/workbench/web/src/api/client.ts), [contracts](../apps/workbench/web/src/api/contracts.ts) and [decoders](../apps/workbench/web/src/api/decode.ts) already centralize HTTP access, cancellation and validation. [ConfigurationView](../apps/workbench/web/src/views/ConfigurationView.tsx) demonstrates revision-checked server settings, errors and unsaved changes. [API composition](../apps/workbench/api/application.py), [RequestBoundary](../apps/workbench/api/boundary.py), [shared DTOs](../apps/workbench/contracts/schemas.py) and [safe events](../apps/workbench/observability/events.py) are the existing HTTP and observability owners.
- [MAF configuration](../apps/maf/src/agent_runtime/configuration.py) maps `semantic-review` to `gpt-6.1-sol` and `semantic-review-6.2` to `gpt-6.2-sol`. The former has candidate input admission 16,384 and output ceiling 32,000; the latter has 8,192 and 2,048 respectively. The 0.3.1/v8 PASS is historical; the capacity/cache candidate still requires qualification. The existing shared pricing constants are not proof of distinct verified tariffs for the two models.
- [Judge registration](../apps/maf/src/agent_runtime/agents/semantic_judge/agent.py) currently allows only `semantic-review` for all four modes. Merely exposing the existing alternate profile in a dropdown cannot enable it: the runtime will reject unsupported capability. [Calibration runner](../apps/maf/calibration/run.py) also pins the default profile in its preflight and request construction. Alternate profile selection requires a real profile-aware qualification path and immutable manifests; do not remove the allowlist or inherit the GPT-6.1 Sol PASS.
- [MAF contracts](../apps/maf/src/agent_runtime/contracts.py) already expose request/profile, runtime/model/prompt/schema identity, elapsed time, provider correlation, input/output/reasoning/cached-read usage, cost estimates and typed failures. [MAF-002](maf/TASK-MAF-002-semantic-judge-agent.md) owns cache writes, ordinary input accounting, tariff evidence, wire measurements and further qualification. Consume those contracts instead of duplicating calculations in UI.
- [CLI](../apps/maf/src/agent_runtime/cli.py) returns exactly one terminal JSON result on stdout. The current adapter uses non-streaming Responses requests; the runner writes manifest, completed case rows and final summary, but does not publish a UI-facing in-flight stream. Actual token counts normally arrive on provider completion. Real-time run status and per-completed-call accounting are achievable without token streaming; exact incremental token counts inside an unfinished request are not currently available.
- [MAF architecture](maf/MAF_ARCHITECTURE.md) and DATASET-002 keep the local evaluator under `.local/evaluation-holdout/quality-check/` as owner of source preparation, approved payloads, scoring and resume. It uses the versioned CLI, not shared SDK imports. Raw artifacts are ignored locally and were not inspected. No production API/UI was previously required for this evaluation. This explicitly authorized task adds an optional local operations projection only, not a new evaluator or production dependency.
- [Full-input pilot](evidence/dataset-semantic-pilot-full-2026-11-28/report.md) records 46 real requests, 89,152 input tokens and 27,873 output tokens including 7,971 reasoning tokens, estimated USD 0.551771 for the final v8 replay. It does not expose a live timeline or cache-write totals. Do not seed a live dashboard with those figures as if they were current activity.

Reinspect current files, scoped instructions and the actual caller before implementation. If MAF-002 changes its interfaces, adapt to the final versioned contract, not assumptions from this snapshot.

### Current selection and telemetry evidence — 2026-11-28

At `0a8617f0f96dcc2981669eaa730348b779734afa`, both Sol profiles already share 16,384 input admission units / 32,000 output tokens and the four-mode allowlist. [MAF operations](../apps/maf/src/agent_runtime/operations.py) still returns `historical_pass` only for GPT-6.1 Sol medium and `offline_only` otherwise. [Workbench operations](../apps/workbench/agents/operations.py) `_selectable` requires a historical or joint PASS and matching qualification revision; this is the reason the alternate is disabled. [AgentQualification](../apps/workbench/contracts/schemas.py) and strict [TS decoder](../apps/workbench/web/src/api/decode.ts) encode this legacy policy. Ten model/effort profiles and inline Run history expansion already exist; preserve them. Change entitlement only, not access and budget guards. Current cache writes/ordinary input and detailed provider diagnostics remain missing upstream. Use the MAF-002 completion contract, not guessed UI values. The prior C snapshot remains historical.

## D. Goal

### Operator refinement (2026-11-28)

Latest-run follow-up: the operator explicitly removed the standalone Latest run block. Keep one model configuration surface, Activity for the chosen run, and Run history as the only home for run totals/details. Selecting a history row expands its actual details inline and follows that run's activity; no duplicate summary is shown by default. Retain checkpoint provenance, missing/partial accounting and model mismatch/error states inside the expanded history row.

Follow-up verification (2026-11-28, inspected working tree based on `f0e363cfcce7411cc603e5fed35c178af2b71784`):

- [x] The actual primary HTTP catalog now returns 10 runtime profiles: Low, Medium, High, Xhigh and Max for each Sol model. The existing default IDs and environment override still work. Only the historical GPT-6.1 Medium default retains qualified activation; no evidence was copied to new variants.
- [x] Max is accepted by the canonical HTTP schema and the regenerated OpenAPI matches the application. Offline real-SDK transport tests verify `reasoning.effort=max` for both models without external requests.
- [x] Removed Latest run, its component and unused summary/progress layout. Run history rows expand/collapse actual totals and diagnostics inline; model settings remain a single compact panel.
- [x] Passed all 128 MAF tests, MAF Ruff/format/mypy, seven targeted agent HTTP tests, the published-OpenAPI parity test, targeted API Ruff/format/mypy, all 418 frontend tests, frontend typecheck/format, script syntax, the scoped design detector and the production build through `start.ps1 -RebuildAll`.
- [x] The actual Live browser shows all five options for both models, preserves Max while switching models, refuses unqualified activation, contains no Latest run heading and opens/closes the preserved 46-checkpoint run under Run history. Restored the original Medium selection without saving a change.
- [ ] No paid provider execution, reasoning requalification, full API/library suite or full isolated 30-event browser replay was run. The provider-support UI is complete; existing semantic qualification and live accounting gates remain open.

Reasoning discovery follow-up: the operator requires every model-supported effort in the dropdown, not just the currently configured default. Official OpenAI model documentation checked on 2026-11-28 lists `low`, `medium`, `high`, `xhigh`, `max` for GPT-6.1 Sol and GPT-6.2 Sol ([6.1 model](https://developers.openai.com/api/docs/models/gpt-6.1-sol), [6.2 model catalog](https://developers.openai.com/api/docs/models)). The current runtime omits `max`, exports one effort per model and the HTTP enum also omits `max`; these are open implementation gaps.

Extend the existing MAF profile loader with real effort-specific variants for each configured Sol model, keeping the base profile IDs and the `MAF_OPENAI_REASONING_EFFORT` override compatible. Export those registered profiles through the existing operations catalog, extend the HTTP enum/OpenAPI to accept `max`, and retain the existing provider adapter's strict reasoning binding. The UI must consume these variants and retain the inspected effort across model changes. Historical Medium evidence remains historical. The current operator decision removes paid qualification entitlement for all ten registered model/effort profiles; never fabricate a PASS. Update owning runtime/API/UI tests and documentation; no provider calls or paid requalification are part of this follow-up.

Inspected against revision `0b42bdd15c07ad2c5e52a28b001ccfd2a7ce42d1` and the existing working tree. The user's presentation finding is open at inspection; the suspected frontend fixture fallback is not present in the implementation. The actual API and durable caller journal supply the checkpoint-only run described below.

The operator requested a compact Agents view with model/reasoning dropdowns sourced only from the server catalog, collapsed model limits/rates, aggregate run usage/cost, and an event-focused Activity table. Remove runtime/profile/tariff/qualification identifiers, repeated identity, mode counts, retention captions, opaque call/case IDs and per-request accounting from this view. This supersedes the earlier requirement to display tariff provenance and qualification revisions on the page; the backend contracts and qualification gates remain authoritative and unchanged. Current inspection confirms that the visible latest run records 46 checkpoint reuses and zero provider requests, rather than fresh inference. Present checkpoint-only runs explicitly and group contiguous checkpoint events without fabricating provider usage. No synthetic events, models, reasoning levels or fallback totals may enter the UI.

Reused owners: `AgentsView.tsx`, `agents.css`, `useAgentOperations.ts` and the existing typed operations API. Add `src/domain/agentActivity.ts` for tested event descriptions/grouping and adjacent tests, plus `views/AgentsView.test.tsx` and `hooks/useAgentOperations.test.tsx` for real-client response/error/selection regression coverage. Model and reasoning options remain limited to registered profiles; unsupported or unqualified choices are never activated. No paid verification run is authorized or necessary for this refinement.

The HTTP profile contract already permits null `reasoning_effort`; align the existing TypeScript DTO/decoder with that contract instead of rejecting a valid catalog. The default run-list request must use the displayed catalog agent, and the view must withhold another agent's cached run during selection changes. Shared test-only metadata fixtures belong in `src/test/agentOperations.ts`. No backend schema or selection qualification policy changes are needed.

Refinement verification:

- [x] Removed the requested metadata strings and per-request columns; kept model/rates details collapsed and run totals separate from Activity. Updated the existing browser smoke selectors, Workbench README and scoped release note.
- [x] Backend catalog remains the sole model/reasoning authority. Revision-checked selection uses the existing API; unavailable combinations cannot be saved. Existing historical and in-flight run identities remain unchanged.
- [x] The real primary API still returns the preserved checkpoint-only run: 46 reused results, zero model requests and unreported cost. The live page explicitly labels that run and groups its 46 checkpoint events into one entry. No synthetic records were written to the operator journal.
- [x] Added 18 tests for real-client catalog/selection/error responses, null reasoning, empty/offline/stale data, agent scope, request cancellation, observed versus missing totals, and event grouping that preserves distinct failure outcomes. All **417 frontend tests** passed. `npm run typecheck`, `npm run format:check`, the production build through `start.ps1 -Rebuild`, `node --check scripts/agents-smoke.js`, and the scoped design detector passed.
- [x] Inspected the actual page in Live: compact dropdowns, disabled alternate activation, expandable details, original model in the latest run, three Activity columns, compact 11px time, no identifiers, four visible activity rows. Checked a 390px viewport: document width 390px, Activity width 273px, no page overflow. Restored the normal viewport and the primary model without saving a selection.
- [ ] The full isolated 30-event browser replay was not rerun; only its updated script syntax was checked. Python suites and paid provider calls were not run for this frontend refinement. Earlier joint-qualification and real-provider accounting gates remain open; this refinement does not claim to close them.

Provide a usable Agents screen in the existing Workbench that:

- shows registered agents, availability and selected/qualified model profiles;
- displays model-specific rates in USD per million tokens and their provenance;
- observes the existing Semantic Judge execution path with live status and cumulative observed usage/cost, including cached reads and writes;
- presents a chronological, sanitized activity log and historical runs after page reload;
- permits explicit model selection for future eligible runs while preserving immutable model/pricing identity for in-flight and historical runs.

Measure end-to-end freshness, arithmetic correctness, failure handling and profile selection using the acceptance criteria in M. Neither the page nor selecting a model starts a billable request.

## E. Scope

Two incremental slices within this task:

1. **Operations visibility:** optional capability discovery, Agents navigation/page, backend-owned profile and tariff read model, safe run/call events, live polling, run history and details, usage and cost projection, error/offline states. Instrument the existing calibration and DATASET-002 execution paths through a neutral event sink; do not create a second runner.
2. **Model selection:** revision-checked selection of both configured Sol models under the shared runtime policy and verified tariff; consume MAF-002 capability/admission policy, not a paid qualification report. Unavailable or incompatible profiles retain explicit operational reasons.

Initial UI is monitor/configuration only; the existing caller remains the authority for starting an external evaluation, source scope, opt-in, budgets and cancellation. Do not make this task a prerequisite for unrelated RAG operation.

## F. Non-Goals

No chat/playground, browser-to-OpenAI connection, arbitrary prompt execution, API key editor, agent builder, new Semantic Judge modes, model switching during a run, automatic fallback or calibration threshold relaxation. No new retrieval, generation, reindexing or golden-set mutation. No independent provider pricing calculator in TypeScript, hidden paid requests, synthetic Live counters, invented tokens/second, ETA or billed cost.

No new SaaS telemetry service, Redis, Qdrant, mandatory Langfuse, second evaluation engine or MAF dependency in Workbench/Haystack. Provider-native token streaming within one call, live reasoning text, raw prompt/response viewer, enterprise remote administration and multi-tenant SaaS rollout are out of scope; a separately justified streaming capability can be specified later.

## G. Architecture / Boundaries

```mermaid
flowchart LR
    Caller["Existing calibration / evaluation caller"] -->|"frozen profile + authorized request"| CLI["Independent MAF CLI"]
    CLI --> Adapter["Qualified provider adapter"]
    Adapter --> Provider["Model provider"]
    CLI -->|"validated terminal result"| Caller
    Caller -->|"safe lifecycle and usage records"| Journal["Local agent operations journal"]
    Catalog["MAF profile / tariff authority"] -->|"versioned safe catalog and selection validation"| Bridge["Optional Workbench operations bridge"]
    Journal --> Bridge
    UI["Agents view"] --> API["Existing Workbench HTTP API"]
    API --> Bridge
    Bridge -->|"revisioned default for future eligible runs"| Caller
```

Arrows represent versioned data exchange, not cross-application imports. The caller is authoritative for the run and physical call lifecycle; MAF supplies validated usage and provider identity. The optional bridge owns safe HTTP projection, journal access and revision-checked selection, not source data or provider execution. MAF owns agent capabilities, provider mappings and canonical model-specific tariff accounting. OPS-001 owns shared observability conventions; reuse them without requiring the full OPS rollout.

| Layer | Impact and owner |
| --- | --- |
| Domain/core | Provider-neutral agent/profile/run/call/usage and price snapshot DTO semantics; reuse existing contracts |
| Application/orchestration | Existing caller emits lifecycle and binds selected defaults at run admission; no new runner |
| Port/interface/contract | Versioned safe operations read/selection interface, typed HTTP and CLI exchange |
| Provider adapter | Existing MAF-002 adapter accounting; no vendor SDK in UI/Workbench |
| Persistence | Bounded durable local operations journal and revisioned selection; reuse existing caller journal/checkpoint storage where possible; no vector-store change |
| Retrieval/RAG | N/A — ordinary search, ingestion and generation unchanged |
| Agent runtime | Existing registry, shared Sol runtime policy, one-shot CLI and joint qualification |
| Security/governance | Server-authorized scope, immutable execution identity, explicit egress and budget policies |
| Observability/evidence | Sanitized event projection, deterministic totals and correlation; no duplicate physical calls |
| Infrastructure/CI/CD | Optional feature discovery and local wiring; no mandatory new service or credential for CI |
| Documentation | Workbench usage, model eligibility, prices, freshness, retention and rollback |

The simplest baseline is a bounded append-only local metadata journal written by the existing caller plus a same-origin read projection. Inspect whether the caller already has safe durable records before introducing storage. Use an optional versioned MAF CLI catalog/qualification exchange (or an existing equivalent) rather than importing MAF Python modules into the API. Do not expose arbitrary paths, start subprocesses from read endpoints, tail raw evaluation payloads, or let the browser invoke the provider. If materially different persistence/transport is required, amend this specification first.

## H. Contracts / Interfaces / Data Model

Finalize field names against current conventions and publish the actual OpenAPI schema and matching strict TypeScript decoders. The following are proposed semantic contracts, not existing endpoints.

| Resource | Minimum fields and invariants |
| --- | --- |
| Agent descriptor | Opaque agent ID, display name, supported modes, availability/reason, runtime revision, current default profile and selection revision |
| Model profile | Profile ID, model/provider display identity, capabilities, reasoning effort, input admission units, max output, cache mode/TTL, qualified/unqualified/blocked/stale state, qualification fingerprint/time, eligibility reason |
| Tariff snapshot | Provider/model/service tier/currency, per-million ordinary input, cached read, cache write and output rates; nullable unsupported rates, TTL/rate band, price source URL, effective/verified date, version/digest, any regional allowance; stale/unknown status. Do not assume model tariffs match. |
| Agent run | Opaque run ID, authorized scope, agent ID/mode or batch kind, origin (calibration/evaluation), frozen profile/model/runtime/prompt/schema/cache policy/tariff identity, queued/start/end timestamps, state, total planned and terminal cases if known, physical requests, cache/checkpoint reuse counts, aggregate observed usage/cost coverage, budget/reserve, last event sequence |
| Physical call | Stable call/attempt ID, run ID, safe case/mode ID, requested and returned model, provider request ID if safe, status, elapsed time, error code/stage, observed usage, frozen tariff identity, estimated cost and reserve, terminal event identity |
| Usage | Total input, ordinary input, cached read, cache write, output, reasoning (subset of output), nullable counts, accounting quality/coverage. Never add cached reads/writes to total input or reasoning to total output. |
| Activity event | Schema revision, scope, run/call IDs, monotonic run sequence, UTC timestamp, allowlisted event/stage/severity/status, bounded reason code, optional numeric metrics. No raw evidence or free-form exception dump. |
| Selection update | Agent/scope, requested allowed profile ID, expected selection revision; server returns authoritative selection and new revision or typed conflict/ineligibility. No arbitrary model/provider URL, tariff, secret, cap or prompt fields. |

Use existing versioned API conventions, e.g. a capability flag plus bounded agent catalog, scoped run list/detail/event cursor reads, and a single selection update. Define read access and ownership on the server; application-level synthetic calibration runs belong to the local operator scope, not to an arbitrary workspace. No cross-scope aggregation without explicit authority.

Lifecycle must distinguish queued, admitted, provider running, output/evidence validation, completed, failed, cancelled, interrupted/unknown and blocked. A terminal event is immutable; duplicates are idempotent and conflicting duplicates quarantined. No inferred provider cancellation on network loss. A physical provider error with usage is accounted for even if the verdict is rejected; a pre-egress failure must not increment physical requests. Reused verdicts are visible separately, never counted as fresh provider calls or new spend.

## I. Repository Files / Components Impacted

The following file-level implementation map was checked against repository commit `397296440c196d8851b1c5f74106db20154a18f7` on 2026-11-28. Existing file links resolve relative to this task. **EDIT** means an expected modification; **ADD** means a proposed new file which does not exist in the inspected tree; **REUSE** means inspect/consume the existing owner rather than duplicating it (edit only if the integration requires it). Reinspect the tree and scoped instructions at implementation start. Update this section before materially expanding the file set or changing an ownership boundary.

### I.1. Frontend — existing files to edit

| Operation | Repository file | Exact responsibility |
| --- | --- | --- |
| EDIT | [apps/workbench/web/src/App.tsx](../apps/workbench/web/src/App.tsx) | Register Agents after Configuration and before Settings, using the existing navigation/rendering and dirty-page guards. |
| EDIT | [apps/workbench/web/src/domain/workbenchLocation.ts](../apps/workbench/web/src/domain/workbenchLocation.ts) | Add the agents page to the existing location model and preserve URL/remount behavior. |
| EDIT | [apps/workbench/web/src/api/contracts.ts](../apps/workbench/web/src/api/contracts.ts) | Define the frontend representation of the server-owned agent catalog, model eligibility, tariff, run, usage and event DTOs; do not create a separate pricing contract. |
| EDIT | [apps/workbench/web/src/api/client.ts](../apps/workbench/web/src/api/client.ts) | Extend the existing typed client with catalog, scoped run/detail/event and revision-checked profile selection operations, reusing cancellation and error handling. |
| EDIT | [apps/workbench/web/src/api/decode.ts](../apps/workbench/web/src/api/decode.ts) | Strictly decode operations responses and the additive capability; preserve nullable counts, decimal-string money, scope and version checks. |
| EDIT | [apps/workbench/web/src/AppNavigation.test.tsx](../apps/workbench/web/src/AppNavigation.test.tsx) | Assert navigation position, active page, URL reload and unchanged Configuration dirty guard. |
| EDIT | [apps/workbench/web/src/api/client.test.ts](../apps/workbench/web/src/api/client.test.ts) | Extend request/cancellation/error and contract regression coverage for the shared client. |

### I.2. Frontend — files to create

All paths below are relative to repository root; no existing feature with these names was found.

| Operation | Proposed path | Responsibility |
| --- | --- | --- |
| ADD | `apps/workbench/web/src/views/AgentsView.tsx` | Agent list, model selection, price panel, live summary, history and timeline; compose existing UI components. |
| ADD | `apps/workbench/web/src/hooks/useAgentOperations.ts` | Single bounded cancellable polling/selection hook, authoritative snapshot and cursor reconciliation, visibility/backoff, stale and reconnect states. No monetary arithmetic. |
| ADD | `apps/workbench/web/src/views/agents.css` | Only Agents-specific responsive layouts and visualization styles; reuse existing CSS variables and component classes. Omit if shared styles are sufficient. |
| ADD | `apps/workbench/web/src/views/AgentsView.test.tsx` | Render verified pricing, shared limits, qualification-aware selection, pending/observed usage, error/empty states and accessibility. |
| ADD | `apps/workbench/web/src/hooks/useAgentOperations.test.ts` | Polling, abort, no overlap, cursor gaps, duplicate events, reconnect, scope changes and stale response tests. |
| ADD | `apps/workbench/web/src/api/agents.test.ts` | Feature-specific strict decoding and client request/response tests, including unknown prices and missing usage. Reuse the existing client test helpers. |
| ADD | `apps/workbench/web/scripts/agents-smoke.js` | Browser acceptance: navigation, model selection, actual operations events, reload, offline behavior and measured event-to-render p95; follow the existing browser smoke conventions. |

Keep the initial view cohesive. Extract additional feature components only for demonstrated reuse or complexity, and record their paths here before adding them. Do not introduce a second global state manager, HTTP client, design system or charting dependency by default.

### I.3. Workbench API and optional operations owner

| Operation | Repository file | Exact responsibility |
| --- | --- | --- |
| EDIT | [apps/workbench/api/application.py](../apps/workbench/api/application.py) | Extend create_app composition and feature capability projection; register optional agent operations routes without making MAF required for readiness. |
| EDIT | [apps/workbench/api/boundary.py](../apps/workbench/api/boundary.py) | Apply existing same-origin/request-intent, request size, error and correlation policies to the new routes; do not add an independent security middleware. |
| EDIT | [apps/workbench/contracts/schemas.py](../apps/workbench/contracts/schemas.py) | Define canonical HTTP DTOs and extend Features/CapabilitiesResponse with optional agent operations availability. |
| EDIT | [apps/workbench/api/openapi.json](../apps/workbench/api/openapi.json) | Regenerate/check the published OpenAPI contract against actual registered routes. |
| EDIT if required | [apps/workbench/configuration/config.py](../apps/workbench/configuration/config.py) | Extend ApiSettings for the optional operator-owned bridge location/availability if no equivalent setting exists; keep secrets out. |
| EDIT if required | [apps/workbench/configuration/configuration.py](../apps/workbench/configuration/configuration.py) and [apps/workbench/api/configuration_http.py](../apps/workbench/api/configuration_http.py) | Reuse existing revision/atomic-write and configuration route patterns where compatible with the authorized model selection contract; do not duplicate settings ownership or add agent settings to retrieval profiles. |
| ADD | `apps/workbench/api/agents_http.py` | Register typed, scoped catalog/run/events reads and profile-selection update; reuse application composition and boundary. |
| ADD | `apps/workbench/agents/__init__.py` | Feature package marker, not a forwarding facade. |
| ADD | `apps/workbench/agents/operations.py` | Optional provider-neutral operations projection: bind authoritative catalog, validate scope and selection, reconcile safe run/call records and expose snapshots. No MAF SDK, provider calls or scoring. |
| ADD if existing caller storage cannot be reused directly | `apps/workbench/agents/journal.py` | Bounded metadata-only journal access, cursor/sequence validation, durable revisioned selection, idempotency and retention. Reuse an existing safe store if found; no raw report reader or new database by default. |
| ADD | `apps/workbench/api/tests/test_agent_routes.py` | HTTP contract, unavailable bridge, scoped reads/pagination, invalid selection, no paid execution, origin/intent and security tests. |
| ADD | `apps/workbench/agents/tests/test_operations.py` | Deterministic snapshot, immutable profile/tariff binding, Decimal totals projection, event reconciliation, unknown/error handling and scope tests. |
| ADD if journal.py is introduced | `apps/workbench/agents/tests/test_journal.py` | Storage/cursor security, duplicates, partial record/restart, retention and conflicting selection revision tests. |
| EDIT | [apps/workbench/api/tests/test_http_contract.py](../apps/workbench/api/tests/test_http_contract.py) | Verify additive capability/OpenAPI and existing HTTP contract behavior. |
| EDIT if ApiSettings changes | [apps/workbench/configuration/tests/test_configuration.py](../apps/workbench/configuration/tests/test_configuration.py) | Verify bounded optional settings and unchanged defaults. |

The new operations package owns metadata projection, not provider pricing, qualification, or the evaluation algorithm. Aggregate existing backend cost estimates without implementing a second tariff calculator. Use the existing local storage authority after inspection; conditional additions are not authorization to create an unnecessary parallel journal.

### I.4. Standalone MAF and evaluator — coordinated integration points

| Operation | Repository file | Exact responsibility / owner |
| --- | --- | --- |
| REUSE (MAF-002 owner) | [apps/maf/src/agent_runtime/configuration.py](../apps/maf/src/agent_runtime/configuration.py) | Canonical shared Sol runtime policy, model mappings, tariff snapshots and cost/reservation calculations. UI-005 consumes the resulting catalog; no duplicate limits or tariffs. |
| REUSE (MAF-002 owner) | [apps/maf/src/agent_runtime/agents/semantic_judge/agent.py](../apps/maf/src/agent_runtime/agents/semantic_judge/agent.py), [apps/maf/src/agent_runtime/agents/registration.py](../apps/maf/src/agent_runtime/agents/registration.py) | Existing mode registry, capabilities and profile allowlist. Both profiles use the same judge and joint qualification; no second agent. |
| REUSE / EDIT if needed | [apps/maf/src/agent_runtime/runtime.py](../apps/maf/src/agent_runtime/runtime.py) | Reuse the existing _AGENTS registry and AgentApplication lifecycle/observation boundary. Expose only allowlisted catalog and safe invocation events if required by the bridge. Coordinate shared code with MAF-002. |
| REUSE / EDIT if needed | [apps/maf/src/agent_runtime/contracts.py](../apps/maf/src/agent_runtime/contracts.py) | Versioned neutral metadata contracts, usage, model/price identity and terminal result; add the minimum operations metadata contract only if MAF-002 does not already supply it. Preserve strict legacy decoding compatibility. |
| EDIT if no equivalent catalog/event interface exists | [apps/maf/src/agent_runtime/cli.py](../apps/maf/src/agent_runtime/cli.py) | Optional versioned metadata-only catalog and event exchange. Preserve the existing single terminal JSON stdout contract; catalog reads must not initialize provider clients or trigger paid calls. |
| REUSE (MAF-002 owner) | [apps/maf/src/agent_runtime/adapters/maf_openai.py](../apps/maf/src/agent_runtime/adapters/maf_openai.py) | Physical dispatch and reported usage evidence, cache accounting and strict transport validation. Do not change provider SDK, prompts, retry or streaming behavior for UI. |
| EDIT, coordinated with MAF-002 | [apps/maf/calibration/run.py](../apps/maf/calibration/run.py) | Emit bounded safe lifecycle records from the existing joint runner, not a second calibration procedure; preserve frozen model arms, manifests, scoring and stdout/JSONL compatibility. |
| EDIT if the associated interface changes | [apps/maf/tests/test_runtime.py](../apps/maf/tests/test_runtime.py), [apps/maf/tests/test_cli.py](../apps/maf/tests/test_cli.py), [apps/maf/tests/test_calibration.py](../apps/maf/tests/test_calibration.py) | Verify catalog/events, zero egress, safe identity, current usage and compatibility without repeating paid qualification. |
| EDIT (local-only existing caller) | `.local/evaluation-holdout/quality-check/` | Locate the existing launch/resume, selected-profile and safe event publication owners; extend them to bind future run defaults and report actual calls. Exact files cannot be verified from Git because this directory is ignored. Inspect locally and record their actual paths in this section before editing; do not invent filenames, commit protected data or create a replacement evaluator. See [DATASET-002](quality/TASK-RAG-DATASET-002-source-grounded-ranking-judgments.md). |

MAF-002 owns shared limits, configured-capability catalog/CLI and cache/accounting; UI-005 owns Workbench selection projection and display. A model switch consumes the current configured policy and never starts a model qualification.

Implementation uses the metadata-only modules `apps/maf/src/agent_runtime/operations.py` and
`apps/maf/src/agent_runtime/operations_journal.py`. The local DATASET-002 entry points are
`.local/evaluation-holdout/quality-check/rag_quality/semantic_judge_cli.py` and
`.local/evaluation-holdout/quality-check/runs/semantic-judge-pilot-full-v8-2026-11-28/replay.py`.
The replay keeps its explicitly pinned qualification and writes a separate operator journal when
enabled. The current rollout reuses the operator-approved v8 GPT-6.1 Sol evidence (runtime 0.3.1).
GPT-6.2 Sol is configured with the shared limits and remains unavailable for selection until a live
qualification arm is available. Live qualification is outside the authorized UI-005 verification.

#### Main Workbench launcher follow-up

At `cce197a`, the regular site on port 4173 rendered Agents while its API returned
`AGENT_OPERATIONS_UNAVAILABLE`. The standalone catalog was valid and the main launcher
had no initialization or startup binding for it. The default local installation now belongs
to `start.ps1`: generate the metadata-only MAF catalog in the checkout's ignored
`.local/workbench-agent-operations` directory, use that directory in the API worker, and
refresh any older API worker owned by this checkout when Agents is unavailable. The launcher
continues to support an explicit operator directory override and protects foreign listeners.
The API still reads the versioned files independently, and the MAF checkout callers discover
the initialized default journal across terminals. The standalone API and installed CLI retain
their independent operation. Regression coverage belongs to `scripts/tests/start.Tests.ps1`
and the existing MAF CLI tests. Workbench and MAF runbooks document the default and manual modes.

### I.5. Reuse references and documentation

| Operation | Repository file | Responsibility |
| --- | --- | --- |
| REUSE | [apps/workbench/web/src/views/RunsView.tsx](../apps/workbench/web/src/views/RunsView.tsx), [apps/workbench/web/src/components/LiveRunDetails.tsx](../apps/workbench/web/src/components/LiveRunDetails.tsx), [apps/workbench/web/src/components/ServerDuration.tsx](../apps/workbench/web/src/components/ServerDuration.tsx) | Existing table/detail/status/duration patterns; do not merge paid agent history into preview/search session runs. |
| REUSE | [apps/workbench/web/src/views/ConfigurationView.tsx](../apps/workbench/web/src/views/ConfigurationView.tsx), [apps/workbench/web/src/components/ConfirmationDialog.tsx](../apps/workbench/web/src/components/ConfirmationDialog.tsx) | Existing revision conflict, error and confirmation interaction patterns. |
| REUSE | [apps/workbench/web/src/styles.css](../apps/workbench/web/src/styles.css), [apps/workbench/web/src/views/views.css](../apps/workbench/web/src/views/views.css) | Canonical design tokens, tables, layout and shared styles. Edit only if genuine shared behavior is required. |
| REUSE / EDIT if required | [apps/workbench/web/src/hooks/useBackendDiscovery.ts](../apps/workbench/web/src/hooks/useBackendDiscovery.ts), [apps/workbench/web/src/domain/backendDiscovery.ts](../apps/workbench/web/src/domain/backendDiscovery.ts), [apps/workbench/web/src/hooks/useBackendDiscovery.test.ts](../apps/workbench/web/src/hooks/useBackendDiscovery.test.ts) | Existing capability discovery and request isolation; account for agent operations in either Preview or Live without coupling to search profile readiness. |
| REUSE | [apps/workbench/observability/events.py](../apps/workbench/observability/events.py) | Existing sanitized operational logging. No new external telemetry backend. |
| REUSE | [apps/workbench/web/scripts/browser-smoke.js](../apps/workbench/web/scripts/browser-smoke.js), [apps/workbench/web/scripts/profile-selector-smoke.js](../apps/workbench/web/scripts/profile-selector-smoke.js) | Browser smoke and actual profile-selection test patterns. |
| EDIT | [apps/workbench/web/README.md](../apps/workbench/web/README.md), [apps/workbench/api/README.md](../apps/workbench/api/README.md) | Agents UI, optional bridge, model selection, routes, usage and operator workflow. |
| EDIT | [apps/maf/README.md](../apps/maf/README.md), [MAF_ARCHITECTURE.md](maf/MAF_ARCHITECTURE.md) | Metadata exchange and unchanged independent MAF boundary; reference shared qualification. |
| EDIT | [docs-website/PROJECT_MAP.md](../docs-website/PROJECT_MAP.md), [docs-website/docs/architecture/rag-runtime-contract.md](../docs-website/docs/architecture/rag-runtime-contract.md) | Navigate new feature ownership and document optional HTTP integration without coupling ordinary RAG operation to MAF. |
| ADD | `tasks/evidence/agent-operations-qualification/report.md` | Sanitized acceptance evidence, exact commands, actual profile/usage parity, event-to-render latency, limitations and unrun gates. Store screenshots/metrics alongside according to existing evidence conventions. |

Follow [AGENTS.md](../AGENTS.md), [Engineering conventions](../docs-website/ENGINEERING.md), [Project map](../docs-website/PROJECT_MAP.md), [MAF scoped instructions](../apps/maf/AGENTS.md), and applicable documentation/release-note scoped guidance. Any required release metadata follows existing conventions; identify the new file before creating it.

### I.6. Explicitly protected components

MUST NOT modify retrieval scoring, search/ingestion/embedding profiles, original sources, golden labels, holdout partitions, historical reports, secrets or default egress behavior. Specifically, existing [Semantic Judge instructions](../apps/maf/src/agent_runtime/agents/semantic_judge/instructions.py), [judge validators](../apps/maf/src/agent_runtime/agents/semantic_judge/validation.py), [calibration controls](../apps/maf/calibration/controls.py) and [calibration scoring](../apps/maf/calibration/scoring.py) are not UI-005 implementation targets. Do not modify ordinary RAG runtime startup or add a mandatory MAF dependency. No task identifiers in code, CSS, telemetry or API names.

## J. Implementation Requirements

1. **Navigation and layout.** Add Agents to main navigation after Configuration and before Settings (preserves Runs → Configuration). Use existing location persistence (`?page=agents`), icon library, active/keyboard state, dirty-navigation protection and responsive layout. Provide registry cards/list, selected agent details, model/pricing panel, live run summary, run history table and activity timeline. Use existing UI tokens; support loading, empty, unavailable, stale, error and reconnect states. Do not invent an independent design system.
2. **Profile discovery and selection.** Keep GPT-6.1 Sol / medium as default and expose GPT-6.2 Sol and all actually supported registered reasoning combinations. Both models use identical application limits (16,384 input admission units, 32,000 output tokens, 16 KiB CLI, 128 KiB response, 45s, shared cache policy); pricing is model-specific even if equal today. Replace historical/joint PASS-based gating in the existing backend and CLI with one versioned configured-capability policy. Keep provider/model identity, allowlist, tariff identity and validity, shared limits (compare reasoning separately rather than requiring the baseline's reasoning value), selection revision, egress/classification, credentials and budget checks. Preserve historical qualification metadata read-only; never emit a fictitious joint PASS. A profile can be selected without contacting the provider; actual access or capability rejection is an operational error on an explicitly authorized run. Freeze the selected model/reasoning/profile/tariff for future run admission; active and resumed runs stay pinned. No automatic model switch or cap lowering. Verify model selection actually reaches the existing CLI/evaluator, with mock SDK and HTTP tests, not another paid calibration.
3. **Price catalog.** On profile choice, render four rates (ordinary input, cached input read, cache creation/write, output) in USD per million tokens, plus tariff version, source, freshness, cache TTL, reasoning effort and limits. Use the provider/model/profile-specific trusted backend pricing owner from MAF-002, verified against the official provider pricing/model sources at implementation and when changing tariff revisions. Price unknown/stale/unsupported must be shown as such, not zero. Do not fetch prices from the provider on every UI render, use unverified model aliases, or hardcode current price values in React. Price updates affect only newly admitted runs; freeze the tariff snapshot before sending. The per-call reserve and aggregate run budget must reflect the real selected profile; cache hits are not guaranteed.
4. **Live event production.** Reuse the existing caller and MAF terminal results. Emit run planned/started, per-call queued/admitted/started, terminal success/failure and run finished events, with observed validation stages where actually instrumented. Publish a start before a physical call; report provider-running while awaiting response; emit final usage only when received/validated. If the CLI caller cannot observe physical dispatch, use truthful invocation-start state rather than labeling it provider-started; add a minimal versioned metadata-only side channel if required, preserving the single terminal stdout JSON contract. No extra provider calls for monitoring.
5. **Near-real-time updates.** Use one bounded cancellable polling hook against the existing API (target 1 second interval while a visible run is active, back off on idle/error, stop on unmount, resume by cursor). A progress/usage update committed by the caller must become visible within 2 seconds p95 on a healthy local connection in the acceptance scenario; report observed event-to-render latency. Deduplicate by stable IDs/sequence, handle reconnect/gaps with a fresh snapshot, no overlapping unbounded polls or stale responses after scope change. Show last updated time and stale/disconnected badge. Preserve active run and history when navigating/reloading; no browser timers invent token counters.
6. **Usage and cost summary.** Display actual observed input, output, total, cached read, cache write, ordinary input and optional reasoning counts; cache read share, request hit rate when eligible telemetry exists, physical requests, completed/planned cases, failed/blocked cases and elapsed duration. Clearly label reported subset counts and missing coverage. Display current accumulated estimated cost in USD with suitable sub-cent precision, per-call breakdown, optional cost-by-category, budget ceiling, pending reserved headroom and estimated savings where valid. All arithmetic uses backend Decimal/accounting owner. Do not multiply all input by one rate, double-count reasoning/cache, apply current tariff to old results, or treat unknown cost as free.
7. **Truthful in-flight behavior.** During each non-streaming request, show running status/elapsed time, last observed totals and current pending reserve separately. Mark exact usage/cost pending until provider telemetry arrives; no incremental estimates labeled actual. Update cumulative totals immediately after each terminal physical request. Optional provider-reported progress may be projected if already supported and qualified; do not enable streaming or change semantic qualification simply to animate the dashboard. For a batch, show progress as terminal cases / planned cases only when planned count is authoritative, otherwise indeterminate.
8. **Run history and logs.** Provide bounded paginated history, filters by agent/status/model, selected run detail and chronological safe activity log with time, mode, opaque case/call IDs, status, latency, usage, cost and error reason. Display requested/served model mismatch and operational failures separately from semantic UNKNOWN/no-answer. Reuse immutable run manifests and append-only safe metadata; no raw JSONL payload viewer, chain-of-thought, raw prompts, source text or untrusted exception strings. Retain a bounded local policy (initial proposed 30 days or 100 recent runs, whichever removes data first; never delete active runs; user-visible retention and storage cap required, adjust with explicit evidence). Do not delete protected calibration/evaluation evidence when pruning UI projection. Restart recovery must classify unfinished state from actual caller evidence, never fabricate completed work.
9. **Optional availability and isolation.** Agents works as actual operations view in either Workbench mode, marked explicitly as agent operations rather than Preview data. Preview fixtures may be used only in tests, not shown as real spend. With no MAF installation, disabled bridge, offline API or no authorized telemetry, show explicit unavailable state; ordinary Workbench features continue unchanged. No implicit external provider calls on mount, navigation, polling, selection, or pricing refresh.
10. **Delivery order.** Integrate MAF-002 telemetry with offline HTTP/browser checks, then observe the first useful DATASET-002 batch. No separate paid UI smoke, pilot or model qualification.

### Activity Log diagnostic usability correction — 2026-11-28

User reports the current Activity Log is uninformative. Reinspect current source at `f0e363cfcce7411cc603e5fed35c178af2b71784`; the earlier compact-view acceptance remains historical, but the instruction to remove all per-request details and identifiers is superseded for this log only. Retain compact layout, model/reasoning dropdowns and expandable Run history rows. Do not restore Latest run or duplicate totals.

**Current evidence:** [agentActivity.ts](../apps/workbench/web/src/domain/agentActivity.ts) collapses checkpoint events into a single count, humanizes reason codes and reduces call data to titles. [AgentsView.tsx](../apps/workbench/web/src/views/AgentsView.tsx) Timeline renders Time/Event/Outcome only, although [AgentCall and AgentEvent](../apps/workbench/contracts/schemas.py) carry case/call identity, mode, elapsed_ms, physical request count, usage, cost, reserve and provider/model metadata. RunSummary hides cache details in a disclosure and does not show all reported cache metrics. [useAgentOperations.ts](../apps/workbench/web/src/hooks/useAgentOperations.ts) keeps the newest 300 events; it does not expose a complete older-event explorer. [operations.py](../apps/maf/src/agent_runtime/operations.py) begin_call uses random case IDs and emits admission before the provider boundary; finish_call maps only schema/evidence validation failures to stages and emits terminal usage/error code, not the detailed failure_reason/failure_field already present in calibration JSONL. A call_pending is not proof of physical egress. The [verification report](evidence/agent-operations-qualification/report.md) used 46 checkpoint reuses with zero provider requests and controlled browser events; it does not establish a live paid audit timeline. The user-visible complaint is consistent with these limitations; no direct screenshot or live journal was available in this review.

Implementation baseline `dc58243` includes the revised selection decision. Installed MAF and Workbench now share additive version 1 metadata for execution eligibility, observed stages, accounting and semantic case summaries. The protected caller bridge is `.local/evaluation-holdout/quality-check/rag_quality/semantic_judge_cli.py`. It reads opt-in bounded MAF stderr metadata and supports checkpoint-only replay through the existing verifier. The separate archived `runs/semantic-judge-pilot-full-v8-2026-11-28/replay.py` and `runs/semantic-judge-pilot-full-v9-2026-11-28/replay.py` represent frozen pilot configurations. The next full OPEN audit owns its source manifest and paid workload.

**Required behavior:**
1. Make the compact Activity table informative by default: timestamp, actual stage/operation, safe human-readable case/family and language or stable scoped case label, operational status, elapsed time, input/output/cache-read/cache-write counts (where reported), per-call estimated cost or pending/unknown. Use expandable details or a drawer for call/provider IDs, requested/served model, runtime/profile, raw allowlisted error code, diagnostic stage/reason/field, reserve, tariff revision and validation outcome; keep raw source/question text, model payloads, secrets and hidden reasoning out. Safe labels may come from the approved public benchmark manifest, not arbitrary untrusted document text or guessed mapping.
2. Within the expanded Run history row, show run-level current stage (reference derivation, evidence judgment, context judgment, scoring/reporting as actually observed), completed/planned counts by stage and overall, physical calls vs reused checkpoints, failures, blocked/unknown, last update, actual cumulative cost, pending reserve and token totals/coverage. Display cache read share/hit rate and writes when observed; missing counts and incomplete costs are not zero. Keep verdict category/grade, context sufficiency and expected-no-answer distinct from operational completion. If semantic summaries are unavailable, explicitly label them unavailable; do not infer them from status.
3. Preserve the caller's existing safe case/occurrence identity through begin_call, finish_call and resume instead of unrelated random IDs whenever the caller has a trusted identifier. Publish bounded safe diagnostic metadata from the existing observation/result and caller, using stable allowlisted enums and validated public case metadata or scoped opaque IDs. Instrument actual admission, physical dispatch/response and validation transitions only at their real boundaries, or label invocation pending when not observed. Link each attempt, terminal outcome and case completion; one physical call contributes cost/usage at most once, even when invalid or failed. Reused checkpoints never increase physical calls or current spend.
4. Add filter/search by operation, case, status/severity and cache/reuse where supported; expandable checkpoint groups retain access to individual records, not just totals. Keep compact latest-first activity, live follow/pause, clear visible-range indicator and bounded cursor-based access to earlier events beyond the current 300-row window; no unbounded browser memory or misleading 'complete history'. Preserve existing 1-second polling, reconnection, immutable snapshots and 2-second p95 target. Raw logs/JSON payloads remain protected.
5. Reuse the existing journal/API and CLI metadata-only path; do not create another event bus or pricing calculator. Any added fields need compatible versioned producer/backend/TS decoders and old-journal handling. MAF-002 owns implementation of missing cache and usage telemetry; UI-005 consumes it. No paid model qualification or UI-only provider call. Prove with synthetic/retained records that at least a start, one success with usage, one validation error, a blocked call, expected-no-answer diagnostic where available, and a checkpoint-only resume are distinguishable and traceable. Observe the first useful DATASET-002 run when it executes; prior to that record live telemetry not yet observed. Do not block engineering completion on a paid UI-only run.

**Exact file map for this correction (existing files, not new duplicate components):**

| Operation | File | Responsibility |
| --- | --- | --- |
| EDIT | [apps/workbench/web/src/views/AgentsView.tsx](../apps/workbench/web/src/views/AgentsView.tsx), [agents.css](../apps/workbench/web/src/views/agents.css) | Render compact informative activity rows, expandable details, run-stage and usage metrics. |
| EDIT | [apps/workbench/web/src/domain/agentActivity.ts](../apps/workbench/web/src/domain/agentActivity.ts), [agentActivity.test.ts](../apps/workbench/web/src/domain/agentActivity.test.ts) | Preserve semantic/operational identity and expandable checkpoint groups; format safe structured facts, not generic humanized status alone. |
| EDIT | [apps/workbench/web/src/hooks/useAgentOperations.ts](../apps/workbench/web/src/hooks/useAgentOperations.ts), [useAgentOperations.test.tsx](../apps/workbench/web/src/hooks/useAgentOperations.test.tsx) | Bounded earlier-event access, visible-range and live-follow state; preserve current polling/cursor protections. |
| EDIT as needed | [apps/workbench/web/src/api/contracts.ts](../apps/workbench/web/src/api/contracts.ts), [decode.ts](../apps/workbench/web/src/api/decode.ts), [client.ts](../apps/workbench/web/src/api/client.ts), [apps/workbench/contracts/schemas.py](../apps/workbench/contracts/schemas.py), [apps/workbench/api/openapi.json](../apps/workbench/api/openapi.json) | Compatible bounded optional event diagnostics and history access. |
| EDIT as needed | [apps/workbench/agents/operations.py](../apps/workbench/agents/operations.py), [journal.py](../apps/workbench/agents/journal.py), [apps/workbench/api/agents_http.py](../apps/workbench/api/agents_http.py) | Reuse projection and existing cursor/journal, retain safe older events and idempotent accounting. |
| EDIT as needed, coordinate MAF owner | [apps/maf/src/agent_runtime/operations.py](../apps/maf/src/agent_runtime/operations.py), [operations_journal.py](../apps/maf/src/agent_runtime/operations_journal.py), [cli.py](../apps/maf/src/agent_runtime/cli.py), [apps/maf/calibration/run.py](../apps/maf/calibration/run.py), [runtime.py](../apps/maf/src/agent_runtime/runtime.py), [adapters/maf_openai.py](../apps/maf/src/agent_runtime/adapters/maf_openai.py) | Propagate safe case and observed lifecycle/diagnostic metadata, preserve single terminal stdout and exact provider guard; no change to model behavior. |
| EDIT local-only if necessary | `.local/evaluation-holdout/quality-check/rag_quality/semantic_judge_cli.py` and existing full-audit caller (inspect actual owner locally) | Publish coherent run/stage/case identities and safe outcomes; do not duplicate evaluator or edit frozen replay evidence. |
| EDIT | [apps/workbench/web/src/views/AgentsView.test.tsx](../apps/workbench/web/src/views/AgentsView.test.tsx), [apps/workbench/web/src/test/agentOperations.ts](../apps/workbench/web/src/test/agentOperations.ts), [apps/workbench/web/scripts/agents-smoke.js](../apps/workbench/web/scripts/agents-smoke.js), [apps/workbench/api/tests/test_agent_routes.py](../apps/workbench/api/tests/test_agent_routes.py), [apps/maf/tests/test_cli.py](../apps/maf/tests/test_cli.py), [apps/maf/tests/test_calibration.py](../apps/maf/tests/test_calibration.py) | Test meaningful activity on distinct successes/failures/resume, historical records, correct cost, and safe field compatibility. |
| EDIT | [apps/workbench/web/README.md](../apps/workbench/web/README.md), [apps/workbench/api/README.md](../apps/workbench/api/README.md), [apps/maf/README.md](../apps/maf/README.md) | Document actual log semantics, missing telemetry and history access. Publish additive sanitized evidence; do not overwrite the historical verification report. |

### Additional implementation map for removal of qualification gates

- EDIT [apps/workbench/agents/operations.py](../apps/workbench/agents/operations.py) `_selectable`, `_capacity` and selection validation: consume MAF-002's configured-capability policy, remove historical/joint PASS entitlement, preserve tariff/identity/revision and common resource guards.
- EDIT [apps/workbench/contracts/schemas.py](../apps/workbench/contracts/schemas.py), [api/openapi.json](../apps/workbench/api/openapi.json), [TS contracts](../apps/workbench/web/src/api/contracts.ts), [TS decode](../apps/workbench/web/src/api/decode.ts): additive/versioned eligibility and cache/usage/diagnostic contract; old journal records and historical qualification metadata still decode without relabeling.
- EDIT [apps/workbench/web/src/views/AgentsView.tsx](../apps/workbench/web/src/views/AgentsView.tsx) model panel and run summary: enable both eligible configured models, display actual operational availability and informative cache/cost/activity data; no qualification badge prerequisite.
- EDIT [apps/workbench/api/tests/test_agent_routes.py](../apps/workbench/api/tests/test_agent_routes.py), [AgentsView.test.tsx](../apps/workbench/web/src/views/AgentsView.test.tsx), [agentOperations fixtures](../apps/workbench/web/src/test/agentOperations.ts), [agents-smoke.js](../apps/workbench/web/scripts/agents-smoke.js): real selection through API with fake provider/controlled events; no paid call for the switch.
- REUSE/coordinate [MAF operations.py](../apps/maf/src/agent_runtime/operations.py) and [CLI](../apps/maf/src/agent_runtime/cli.py) configured admission from MAF-002. UI/API must not create an independent model policy or pricing calculator.

## K. Security / Governance / Observability

Keep current loopback/same-origin transport, server-generated request/trace identities and request-intent protections. Enforce server-side local operator or WorkspaceContext authorization for catalog mutations and every run/event read; do not infer permissions from a browser-selected scope or accept untrusted file paths. Explicitly bind journal scope at caller admission, reject cross-scope cursor or ID reuse, symlinks/path traversal, stale revisions and duplicate conflicting events. Remote exposure requires separate authorization design and is not enabled by this task.

No API keys, provider credentials, raw payloads, source excerpts, personal/private identifiers or hidden reasoning content in UI, journal, URLs, browser storage or logs. Reasoning token count is allowed, reasoning text is not. Prices and model metadata must originate from trusted configuration, not document content. Escape activity messages and render only allowlisted event codes, not arbitrary HTML or exception bodies. Use safe opaque correlation IDs, bounded fields and restricted local storage; disclose retention. Audit selection changes with old/new profile, revision, scope and safe operator context. Explicit external opt-in and source classification remain required for each authorized run. Monitoring failure must not fabricate spend or verdicts; report missing telemetry coverage and preserve the existing run budget/validation behavior.

## L. Testing / Evaluation / Runtime Verification

- Before running project code, verify `hatch --version`; use scoped configured Hatch checks. For MAF: `hatch run check`, `hatch run types`, `hatch run test`, applicable offline calibration preflight and wheel build. For Workbench API use existing `workbench-api:check/test/types`, HTTP schema parity and focused integration tests. UI: `npm ci` when needed, `npm run typecheck`, `npm run format:check`, `npm test`, `npm run build`.
- Table-driven accounting fixtures: ordinary/read/write/output rates, sub-cent Decimal costs, reasoning subset, missing/invalid usage and prices, known partial sum, failed charged call, pre-egress rejection, reused checkpoint, duplicate events, mixed historical tariff revisions and model mismatch. Compare with hand-calculated server fixtures; UI must display backend totals without recalculating price.
- Profile tests: both configured Sol models selectable with common caps and known tariff without paid qualification; allow supported reasoning settings, reject unknown/unsupported model, stale selection revision, invalid/expired tariff and insufficient admission. Verify selected model reaches caller and frozen run identity; active/resumed runs and historical controls remain pinned.
- Lifecycle/contract tests: start before terminal, pending non-stream usage, incremental completed-call totals, reconnect/reload/history, out-of-order/duplicate events, stale scope, API offline, absent MAF, cancellation/timeout/429/invalid verdict, interrupted caller and partial journal record. Test bounded pagination, retention, one active poll, cursor scope and cleanup. No read/mutation request initiates billable execution.
- Security tests: unauthorized scope, malicious path/cursor/symlink, injected log content, key/source/hidden reasoning leakage, arbitrary profile/URL/tariff writes, origin/intent and revision conflict. Assert existing retrieval and Preview work without the agent integration.
- Real browser smoke via existing Workbench Playwright approach: menu, two model choices and rates, active run events, cumulative costs, log, reload/reconnect and offline state; record screenshots, exact timestamps and measured p95 freshness on at least 30 emitted events across a deterministic local test run. Mark synthetic/mock evidence explicitly.
- Use the first useful authorized DATASET-002 workload to compare real terminal usage and cost to UI/journal; do not perform a separate live smoke or qualification for UI. Offline HTTP/browser and SDK mock-wire tests verify functionality beforehand; label actual provider observation pending until available. Never turn historical evidence into a new model PASS.

## M. Acceptance Criteria

- [x] Activity shows meaningful case/mode, stage, timing, status, per-call reported usage/cost, and actionable safe diagnostic reason; no generic-only timeline, fabricated dispatch, or lost safe metadata.
- [x] Run progress, cache coverage, pending and observed cost, failures, semantic outcomes when available and checkpoint reuse are distinguishable. Older events and grouped checkpoint details remain accessible through bounded controls; preserve original records and accounting.
- [x] Verify a coherent observable batch using existing caller and real HTTP/browser with controlled terminal usage, success/failure/blocked/resume, no double counting, safe legacy event decoding and existing freshness target. Actual paid-run UI evidence remains pending unless observed under authorized execution. [Local evidence](evidence/agent-operations-qualification/report.md#activity-and-configured-selection-follow-up)


- [x] Agents menu and URL remount work using the existing visual/navigation system; Configuration adjacency, dirty guard and other views pass regression tests.
- [x] The real backend catalog shows Semantic Judge, default GPT-6.1 Sol and alternate GPT-6.2 Sol, actual profile limits, eligibility and selected/served identity, with verified model-specific rates or explicit unknown/unavailable state.
- [x] Both configured Sol profiles advertise equal shared limits and are selectable/persisted for future runs using configured capabilities and valid tariffs, without a historical/joint PASS gate; unknown/incompatible profiles are rejected server-side. Historical/in-flight/resumed and explicitly pinned qualification identities remain unchanged.
- [x] Each displayed rate has currency, per-million unit, source, tariff version and applicable cache TTL; price snapshots and actual usage are tied to runs, not the current UI selection.
- [ ] Usage/cost projection matches independently calculated fixtures and actual observed provider records, including cache read/write, reasoning subset, charged failures and unknowns, with zero double-counting on replay.
- [x] During active work, show truthful stage, pending reserve and latest observed totals; completed-call updates arrive within 2 seconds p95 on the documented healthy-local test (at least 30 events), with no fabricated intra-call token/cost updates.
- [x] Scoped run history and safe chronological logs survive reload, handle reconnect/interruption and support bounded pagination and retention. No unauthorized cross-scope access, raw payload, credential or reasoning-text exposure.
- [x] With MAF/bridge unavailable, Workbench search, ingestion, Preview and configuration continue unchanged; no monitoring or selection action sends provider traffic.
- [ ] MAF cache/accounting and Answerability/DATASET-002 ownership preserved; offline, integration and browser checks pass, actual provider observation deferred to useful audit workload if not yet available. No paid model qualification or UI smoke gates.

## N. Documentation / Migration / Compatibility / Rollback

Document how to open Agents, how model selection affects future runs, qualification badges, pricing units/source/freshness, cache read/write metrics, cost versus reserve, per-call update cadence, local authorization, journal retention and unavailable states. Update Workbench and MAF README and project map, plus actual API schema and operator configuration instructions. Keep all documents in Markdown; schema/config/release metadata follow existing code-owned formats.

Use a versioned additive operations interface and bounded metadata store. Preserve existing terminal CLI JSON and calibration reports; if MAF-002 changes strict envelope fields, explicitly migrate compatible consumers before adoption. No source corpus/index migration. Avoid storing selection in browser localStorage as the sole authority. For rollout, enable the optional bridge only after its safe catalog/records are available; allow read-only model discovery if a profile is incompatible or not configured for execution. Roll back via disabling the optional feature or reverting the UI/API projection, retaining authorized immutable audit evidence; keep the existing CLI and caller usable and previous compatible configured profile explicitly selectable. Never silently switch an active run or recompute old costs using a new tariff. Defer provider token streaming and remote/enterprise dashboard deployment.

## O. Mandatory Completion Checklist

- [x] Reinspect actual repository, scoped guidance, local caller and final MAF-002 contracts; verify the EDIT/ADD/REUSE map in I, record exact local-only caller paths, and amend any material scope changes before implementation.
- [x] Implement registry/navigation, optional bridge, durable sanitized event projection, history and live usage/cost dashboard without cross-package SDK imports.
- [x] Verify equal shared limits, configured-capability selection for both models, model-specific tariffs, caller propagation and immutable run binding.
- [x] Verify applicable offline, security, integration and browser tests. Actual provider observation belongs to the next authorized DATASET-002 run.
- [x] Publish sanitized verification evidence and measured local latency/fixture usage parity; preserve historical artifacts and no-answer semantics.
- [x] Update documentation, compatibility and rollback instructions; list changed areas and record the local implementation commit.
- [ ] Mark COMPLETE only after applicable criteria pass with actual evidence; do not treat the specification or a synthetic UI as implementation.
