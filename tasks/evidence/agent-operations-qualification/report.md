# TASK-UI-005 verification

- **Date** 2026-11-28 (Europe/Kyiv)
- **Baseline** `e20568b`, including the shared Sol capacity from `997e694`
- **Status** Implemented and verified locally. Live provider and joint qualification gates remain open.

## Configured profiles

| Model | Profile | Input admission units | Generated tokens | Eligible evidence |
| --- | --- | ---: | ---: | --- |
| GPT-6.1 Sol | `semantic-review` | 16,384 | 32,000 | Operator-approved historical v8 pass on runtime 0.3.1 |
| GPT-6.2 Sol | `semantic-review-6.2` | 16,384 | 32,000 | Offline capacity checks only. Model selection is disabled. |

Both profiles also expose the current 16 KiB request envelope, 128 KiB response limit, 45-second deadline and 30-minute explicit cache policy. The real catalog returned both profiles through the Workbench API. The eligibility projection carries the v8 fingerprint and timestamp for the primary profile. [Historical pilot](../dataset-semantic-pilot-full-2026-11-28/report.md) · [MAF qualification record](../../maf/TASK-MAF-002-semantic-judge-agent.md)

On 2026-11-28 in Kyiv, the OpenAI Standard short-context table listed both models at $2.00 ordinary input, $0.10 cache reads, $2.50 30-minute cache writes and $10.00 output per million tokens. The runtime's existing conservative estimator applies the 30-minute write rate to input outside reported cache reads and includes its configured regional allowance. Historical and current estimates are before any account credits. [OpenAI API pricing](https://developers.openai.com/api/docs/pricing)

## Verification levels

| Level | Execution and result |
| --- | --- |
| Standalone MAF | From `apps/maf`: `hatch run check`, `hatch run types`, `hatch run test` (116 passed), `hatch run calibrate --check` (32 frozen cases), and `hatch build` (sdist and wheel). |
| Workbench API | From the root: `hatch run workbench-api:check`, `hatch run workbench-api:types` and 53 focused HTTP and configuration tests, including schemas, decimal accounting, charged failures, duplicate records, retention, scope, symlink rejection, and revision-checked selection. |
| Workbench web | From `apps/workbench/web`: `npm run typecheck`, `npm run format:check`, `npm test` (399 passed) and `npm run build`. The navigation test covers the URL remount and the unsaved Configuration guard. |
| Actual MAF to HTTP | An unpinned synthetic Judge input entered the installed CLI with `--use-operations-selection --data-classification synthetic`. The CLI froze the same default revision published by the API, recorded `EGRESS_DISABLED` with zero provider requests, and served the complete lifecycle with no cost or usage from both history endpoints. |
| Actual DATASET-002 caller | Reused the 46 saved v8 checkpoints through the existing local caller on the pinned runtime 0.3.1 identity. The verification disabled the provider-call and key-loading functions. The HTTP projection returned 46 reused cases, 0 physical requests, and a null estimated cost. Checkpoint and audit payloads remained with the evaluator. |

## Browser verification

The [Playwright smoke script](../../../apps/workbench/web/scripts/agents-smoke.js) drove local Chrome against the real Workbench API and Vite frontend on isolated loopback ports 8123 and 8124. The catalog came from the installed MAF CLI. The smoke appended controlled, labeled usage events in an isolated journal and read them through real HTTP. It checked navigation, eligibility, limits, rates, pending reserve, physical requests, reuse, history filtering, reload, disconnect, recovery and persistent selection with a simulated eligible alternate profile.

The cost fixture uses one physical request per completed call, with 100 input tokens including 20 cache-read tokens and 10 output tokens including 3 reasoning tokens. The expected estimate per request is USD 0.0003322, using the existing regional allowance. The checkpoint reuse event adds one case and zero physical requests. The browser did not send a provider request.

Across 30 completed-call observations, event commit to matching activity row took **1,036 ms p95** using the nearest-rank calculation (635–1,037 ms sample range). The terminal display matched the fixture's 30 physical requests, one reused checkpoint, 3,300 total tokens and USD 0.0099660. The check timed a healthy local connection and recorded browser DOM updates, without provider latency.

## Main launcher follow-up

The primary Workbench on port 4173 initially returned HTTP 503 with `AGENT_OPERATIONS_UNAVAILABLE`. An ordinary `.\start.ps1` run with the directory variable unset initialized the local catalog, replaced the checkout's API worker, and reused the running site and validator. The primary same-origin endpoints then returned both Sol profiles and the preserved run with 46 reused checkpoints. The open Agents tab showed Connected. A second plain startup retained the API process and the journal.

All 27 launcher tests, 117 offline MAF tests, six targeted API route tests and 399 web tests passed. MAF Ruff and mypy, the web type and formatting checks, and the web build passed. The bootstrap exported metadata with zero OpenAI requests.

## Scope and open gates

- MAF terminal metadata currently reports cache-read counts. Ordinary input and cache-write counts remain unavailable unless a provider measurement explicitly supplies them. The browser does not derive either from the remaining input count.
- Provider traffic was disabled during verification. Real-provider post-call telemetry for this UI and a jointly qualified GPT-6.2 Sol arm remain unverified. The prior v8 proof remains historical.
- `hatch run workbench-api:test --tb=short` returned 1,184 passed, 225 skipped and the same two failures seen on the baseline. The baseline capability expectation omits `upload_folders`, and the Markdown test expects revision `r1` while the configured parser reports `r3`. The six new agent route tests passed.
- The implementation commit containing this report includes the Workbench UI, API, schema, release note, project map and MAF catalog/operations support. The existing protected DATASET-002 caller changes live in the two ignored paths documented in the task's section I.4.

[Operator setup and rollback](../../../apps/workbench/api/README.md#local-agent-operations) · [TASK-UI-005](../../TASK-UI-005-agent-operations-model-selection-and-live-usage.md)

## Activity and configured selection follow-up

The updated task and model-selection policy came from `dc58243`. The installed MAF CLI exported ten compatible profiles with the shared Sol caps and valid tariffs. The API advertised them all for future unpinned runs. A Chrome test saved and reloaded GPT-6.2 Sol Max against the actual isolated catalog. A separate CLI test resolved the same selection and stopped at the external-access guard with zero requests. Previous calibration and checkpoint bindings retain their original model and profile.

| Verification | Result |
| --- | --- |
| Existing MAF calibration caller, SDK mock transport, real Workbench HTTP and Chrome | The run exposed one success with usage, one charged schema rejection (`output_schema`, `schema_list_type`, `coverage_gaps`) and one invocation blocked before egress. Two controlled requests supplied 152 input and 58 output tokens, 24 cache-read tokens and 48 cache-write tokens. The cumulative observed estimate was USD 0.00094864. No request reached OpenAI. |
| Existing DATASET-002 caller, checkpoint-only, real Workbench HTTP and Chrome | The verified v8 plan restored 37 evidence and nine context checkpoints, with three independently established no-answer expectations on the context records. The API showed zero current physical requests and null current cost. The browser expanded the grouped context records and showed the expected-no-answer field on the individual record. A missing checkpoint was rejected before CLI invocation or credential access. |
| Browser timing, retention and reconnect | The existing isolated Chrome smoke observed 30 controlled terminal events at 1,036 ms p95. The browser traversed 326 retained records to sequence 1, and the fixture still totaled 3,300 tokens and USD 0.0099660 exactly once. It exercised pause/reconnect and reloaded the selected profile. |
| Standalone MAF | 141 offline tests, Hatch lint/format/types, 32-case offline calibration preflight and wheel build passed. The latest calibration mock recorded 4,972 wire bytes on each dispatched attempt, no wire bytes on the blocked attempt and the `no-breakpoint/v1` layout for the measured 317-token rubric. The Workbench HTTP contract decoded all three records. Separate SDK mock tests verified static developer-only breakpoints on an eligible synthetic rubric. |
| Web | All 423 Vitest tests plus typecheck, Prettier and production build passed. |
| Workbench API | All eight agent route tests and the checked-in OpenAPI parity test passed. The broader 39-test HTTP/API run had 38 passes and one pre-existing failure in the import-boundary test. The local reranker has imported `httpx` since `5bb7621`, and its adapter path is absent from that test's allowlist. |

Token and cost telemetry came from the controlled SDK response and the existing standalone pricing path. Partial coverage and conservative estimates are shown separately. Run history presents the last committed update and reports per-operation counts only where their identities were observed. The actual provider/cache observation remains for the first useful authorized DATASET-002 workload. No new paid model qualification ran.

The primary Workbench was rebuilt and verified on port 4173 in Live mode. The main API advertised five available reasoning levels per Sol model and served the existing checkpoint-only run with 46 reused results. The mock calibration records stayed in the isolated verification journal.

## Activity and Spend geometry — 2026-11-29

Baseline inspected: `806d723`. This additive record supersedes the earlier Activity geometry only. The task file contained committed merge markers between the completed telemetry work and the newer geometry decision; the newer explicit layout decision was retained and the historical verification above remains unchanged.

- [x] Preserved IBM Plex Sans, JetBrains Mono, existing CSS variables, controls, navigation, configured models and reasoning levels. Adapted the pinned Enterprise Run Detail geometry and tail interaction, without its router, transport or pricing logic.
- [x] Replaced the wide Activity table with a chronological bounded event stream and a 326px Spend rail. Model configuration remains above, Run history below; totals no longer require expanding history. There is no separate Latest run panel.
- [x] Event rows retain sequence, time, actual operation/stage, safe identity/language and outcome. Per-call usage/cost, IDs, cache savings when supplied, diagnostics and semantic outcomes expand on demand. Checkpoint groups retain individual original records; case filtering correlates attempts.
- [x] Tail on follows the bottom of the stream. Tail off, keyboard/scroll inspection, expanded events and older pages preserve the event anchor. The selected run snapshot and Spend keep updating independently. Fixed the selected active run falling outside both bounded history pages while paused. Delayed run switching clears prior-run events and changes Spend atomically.
- [x] Spend uses the authoritative run snapshot, including observed cost, ordinary/read/write/reasoning/total tokens, coverage, cache share/hit rate, pending reserve and progress. Missing values remain missing, observed zero stays zero, failed charged calls stay counted and checkpoint replay adds no current spend. No frontend price calculation or backend/API schema change.

### Verification

| Check | Observed result |
| --- | --- |
| Frontend | 444 tests passed; TypeScript, Prettier, script syntax and production build passed. The root `start.ps1 -Rebuild` served the updated primary site on port 4173. |
| Design scan | Scoped Impeccable detector returned `[]`. |
| Real HTTP/browser controlled replay | Existing smoke against an isolated journal/API on ports 8123/8124; 30 completed calls, charged validation failure, blocked pre-egress call, semantic diagnostic, grouped checkpoint reuse, history reload/filtering, model selection persistence and disconnect/reconnect passed. No OpenAI traffic. |
| Freshness/accounting | 1,040 ms p95 across 30 terminal observations. Fixture totals were 30 physical calls, 3,300 tokens and USD 0.0099660 exactly once. Paused tail still refreshed final work counts/cost. All 326 durable events remained reachable through bounded pages. |
| Geometry | 1440px: 942px stream + 326px rail; 1292px: 794px + 326px; 390px: one 290px column. Document width matched viewport at every size. Inspected dense rows, expanded diagnostics, model details and mobile Spend; no page overflow, clipped data or competing style system. |
| API/backend | All 21 agent route cases passed in the configured Workbench suite. The alias always prepends `apps/workbench`, so the attempted focused command ran the broader suite: 1,332 passed, 225 skipped, 3 failed. Failures are the previously recorded database-capability expectation, provider-import boundary and Markdown r1/r3 expectation. Their implementation/test files have no changes in this delivery. |

Evidence: [browser metrics](geometry/browser.json), [1440px](geometry/activity-1440.png), [1292px](geometry/activity-1292.png), [390px Activity](geometry/activity-390.png), [390px Spend](geometry/spend-390.png). Screenshots use controlled synthetic journal records and show expanded model/event details; the normal model-details default remains collapsed. The production view was checked separately against its real read-only catalog and existing history.

Reused owners: `useAgentOperations` polling/cursors and revision-checked selection, `agentActivity` grouping/filters, typed API client/decoder/contracts, backend journal/accounting projection and existing smoke. Extracted `AgentEventStream` and `AgentRunSpend` for independent display responsibilities; `agentOperationsDisplay` shares existing formatters. README, release note, task checklist and explicit sanitized artifact allowlist were updated.

Limitations: this UI delivery performs no new paid call or model qualification. Comparison with an actual authorized DATASET-002 provider workload remains pending. Aggregate cache savings are not in the current run DTO; the rail does not reconstruct them from a partial event page. Supplied per-call savings are available in event details. Full Haystack/MAF suites, database integration with configured test DSNs, and new live provider qualification were not run. Concurrent MAF/evaluator edits in the shared working tree were left to their existing owner.

### Equal heights and reduced event details — 2026-11-29

- [x] Event stream now stretches to exactly the desktop Spend height using the existing grid and a flexible, internally scrolling event viewport. No resize observer, extra polling or fixed copy of Spend's height was introduced. Mobile retains independently stacked panels.
- [x] The shared expanded-event component omits Event sequence, Case, Call ID, Requested model, Served model, Runtime revision, Profile, Tariff revision, Estimate basis and Estimated cost, for both individual and grouped events. Token usage, timing, provider request identity and validation/semantic diagnostics remain. Backend records and accounting contracts are unchanged.
- [x] All 444 frontend tests, TypeScript, Prettier, smoke-script syntax and the production rebuild passed. The design detector returned `[]`. Updated browser-smoke assertions enforce equal desktop heights and the absent detail labels.
- [x] Read-only browser checks against the rebuilt primary Live view verified equal 876.1875px panel heights at both 1440px and 1292px, also with an expanded event and open Filters; 390px retained no horizontal page overflow. The inspected physical-call detail retained measured usage and excluded all ten removed labels.

Changed owners: `AgentEventStream.tsx`, `agents.css`, the existing view tests and smoke script, README, task decision and release note. Reused the existing grid, shared fact renderer, stream controls and run snapshot. This presentation refinement did not rerun the full isolated 30-event replay or backend suites and made no provider requests; their earlier results above remain historical.
