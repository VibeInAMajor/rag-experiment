# RAG review, cache and observability implementation — 2026-11-29

**Created:** 2026-11-29  
**Updated:** 2026-11-29  
**Inspected baseline:** `cde6cdd`, plus the independently inspected current working tree.  
**Status:** IN PROGRESS. The requested 103 additional evaluations are complete: 105 unique logical assessments are authenticated, including the two earlier results. Retrieval improvements and independent R2 execution are complete with NO-GO for the unchanged quality gate. Six actual answers and six of twelve paired judge views are complete. Further paid continuation is gated by concurrent shared-ledger ownership reconciliation; the full corrected OPEN audit remains incomplete. Historical snapshots retain their original observation scope.

## Scope and already implemented owners

The supplied improvement brief was checked against source, current tasks and runtime records. Existing MAF 0.4.2 larger intake, 90-second deadline, 32,000-token output, `judge_evidence/5`, scoped caching, quota/wire measurements, immutable receipts, aggregate budget ledger, Activity/Spend and the real local Langfuse integration were reused. They were not reimplemented from obsolete diagnostic reports. Enterprise AI Development Pipeline is the user's own project; source reuse is unrestricted. Actual pinned donor code and tests at `955fd049949d3fc462d555be14774e4b255aa15c` were inspected for each changed owner.

| Responsibility | Owner | Current delivery and evidence boundary |
| --- | --- | --- |
| Runtime/cache reliability | [MAF-002](../../maf/TASK-MAF-002-semantic-judge-agent.md) | Runtime 0.4.3/cache v3 includes unchanged native structured-output schema in its offline prefix estimate; stable scope/key binding and actual SDK wire are tested. Missing tokenizer reports its real bypass reason. Actual creation/read reuse passed on two useful assessments. |
| Evaluation identity/reuse/budget | [DATASET-002](../../quality/TASK-RAG-DATASET-002-source-grounded-ranking-judgments.md) | Reused exact request/material identity, original physical producer receipts and selective invalidation. Fully cached replay needs no fresh reserve; avoided invocations and recorded avoided costs remain separate from charges/provider caching. Additive v3 assessment lineage, explicit independent namespaces and opt-in capture passed the final unified caller/HTTP checks. |
| Rejected output diagnostics | MAF-002/DATASET-002 boundary | Implemented disabled-by-default capture into an explicitly selected existing protected local directory, bounded atomic publication and original request/profile/schema digests. Offline replay reuses the existing validators with no provider invocation and always returns `admitted_as_judgment=false`; ordinary outputs/logs remain raw-free. |
| Retrieval/context selection | [EVIDENCE-002](../../quality/TASK-RAG-EVIDENCE-002-bounded-context-and-required-facet-coverage.md) | Bounded packing, query-clause analysis, marginal ranking, native fusion and indexed-neighbor navigation are implemented and tested. Compact citation serialization improves matched OPEN serialized-budget coverage; other experiments do not qualify a consistent gain. Full provenance and unchanged source text remain bound to each pack. |
| Operations and financial visibility | [OPS-001](../../TASK-RAG-OPS-001-tracing-evaluation-and-search-quality-gates.md), [UI-005](../../TASK-UI-005-agent-operations-model-selection-and-live-usage.md) | Collapsed cache/composition/quota/savings details, exact signed savings with coverage/rejection reasons, incremental closed-event export and bounded native candidate diagnostics are implemented. Active agent and Live lexical collector readback passed. Original equal-height layout and removed-field decisions remain. |

No new task ID, evaluator, cache service, provider pricing engine, persistence layer or mandatory collector was introduced. Existing task specifications retain A–O structure and dated fields. Historical failures, plans, receipts and measured NO-GO outcomes remain historical.

## Confirmed defects corrected

1. Cache prefix eligibility omitted the stable native output schema. Under v3, measured offline static estimates are 964/1,221/945/1,294 tokens for reference/evidence/context/answer respectively. Evidence and answer become eligible without padding. This does not prove provider caching.
2. The evaluator reserved `max_new_calls × reserve` before discovering validated reuse. It now authenticates replay and duplicate logical contexts before reserving actual bounded pending sends.
3. Supplementary exact savings could disagree with their own recorded cost or tariff. The canonical projection now drops that supplementary claim with a finite rejection reason, preserving independently valid recorded cost.
4. Independently summing bounded decimal amounts could produce a half-populated aggregate rejected by the frontend. Overflow now clears the amount pair atomically with `aggregate_limit`; per-call observation coverage is retained.
5. A missing tokenizer could be described as a short schema-aware prefix. v3 now reports `tokenizer_unavailable`, with no invented complete-prefix estimate.
6. Containment used substring presence anywhere in a parent. It now requires the child's exact declared relative source interval, with wrong-occurrence and Unicode regressions.
7. Three pre-existing test failures were stale against executable contracts: missing false `upload_folders`, generic r1 expectation for qualified Markdown r3, and the pre-existing reranker HTTP adapter absent from the exact path permission list. Assertions now match those exact existing owners; no runtime qualification gate was lowered.
8. The caller's finite diagnostic allowlist omitted cache policy v3. New events now preserve it; the owning projection corrects only an actually missing field for the exact Semantic Judge 0.4.3 contract, preserving explicit policies and raw journal bytes.
9. A legitimate bridge update made the old source-bound admission stale and blocked continuation. Explicit additive admission revisions now rerun the same strict current-source preflight while preserving the canonical operations directory, semantic identities and old receipts. The original zero-egress readmission admitted 105 requests, preserved 222 historical files byte-for-byte and authenticated the then-completed two producers. Subsequent paid continuation is reported separately; that readmission itself made no provider call.
10. An unexpected exception during offline rejected-output replay could escape as a traceback containing private validator text. Application and CLI boundaries now emit one fixed unavailable summary without the exception text; regressions cover both boundaries and zero provider calls.
11. A configured credential represented by JSON escapes could bypass a literal raw-text check. The capture guard now normalizes JSON escapes independently of JSON validity, rejecting plain, escaped, duplicate-key and truncated responses containing that credential before retention.

## Observed runtime and matched experiments

### Langfuse readback

Read-only collector verification of trace `e6564c949b11e59721468c9458b4bf54` matched **1,169/1,169 observations**, **152 physical generations**, zero missing/unexpected/duplicate IDs, parent links and canonical accounting metadata. Numeric string representations were compared as exact Decimals. Recorded estimated run cost was **USD 1.4410924**; raw input/output were absent. The verifier used bounded cursor pagination and initiated zero provider calls and zero collector writes. Local credentials, response payloads and verification script remain protected and are not published.

This verifies that actual retained terminal run. The existing mirror now also supports explicit incremental export of immutable closed observations from active runs. Its per-run cursor authenticates both committed-event and acknowledged-span prefixes; the final root is appended only after a real terminal event. Existing terminal cursors and payloads are preserved, and an ambiguous crash may replay the same deterministic IDs rather than claim exactly-once delivery. Langfuse is not the budget authority, and native billing dashboards are not populated by an inferred second price calculation.

Actual readback of the two-assessment active run matches **8/8 observations**, **2/2 physical generations**, no missing/unexpected/duplicate IDs, no metadata mismatches and no raw input/output. The [sanitized readback](active-collector-readback.json) is a collector read, not just an SDK acknowledgement. A one-second upper-bound margin includes the final timestamp boundary; exact trace identity and bounded pagination remain enforced. The mirror separately reports a retained historical terminal-projection mismatch; its cursor is not reset or history rewritten.

The next completed 20-assessment continuation also passed [actual collector readback](continuation-collector-readback.json): **125/125 observations**, **20/20 physical generations**, exact parent/metadata/accounting agreement, no missing/unexpected/duplicate IDs and no raw input/output. Its canonical estimated cost is **USD 0.12441352**. This read-only verification made zero provider calls, zero collector writes and no cursor reset. Later batches and new query/context/generation stages require their own evidence.

That quarantine concerns retained runtime 0.4.0 run `a2a62ac5959d4ee1a6cd53b548da8e07`, with 204 physical calls and 1,635 acknowledged spans. Read-only reconstruction using the original projection matches the retained cursor exactly. The current financial validation changes 54 supplementary diagnostic payloads (52 inconsistent-savings and two model-mismatch reasons), while canonical run cost is unchanged. The mirror correctly refuses to replace acknowledged history. This historical quarantine is separate from the verified new active stream and remains visible as `TRACE_TERMINAL_CHANGED`.

Existing lexical and Dense components now record at most 50 returned-candidate child observations inside their actual retrieval stage. Metadata includes a finite strategy/filter/reason, workspace-scoped chunk hash, native original/returned rank and score/type; query, title and source text are never accessed by the observer. There is no invented reranking stage. Optional observer failure leaves retrieval results unchanged. An ordinary Live lexical search returned three hits; [actual collector readback](retrieval-collector-readback.json) found 10 observations and verified all three candidate hashes, ranks and native scores against the preserved HTTP tuple, with consistent parent/workspace/profile/generation context and no input/output. The lexical HTTP response exposes no index-generation value; collector generation inheritance is checked separately. Dense wiring has focused tests, not a new live Dense qualification claim.

Subsequent [query/context/fusion collector readback](context-collector-readback.json) verifies **102/102 observations** from one actual controlled OPEN capture replay: four query-analysis observations, 51 context observations and 47 fusion observations. All 50 native retrieval signals, original ranks/scores, real per-plane contributions, parent/scope links and canonical metadata match. Seven serialized trial costs were actually measured; 43 skipped trials remain explicitly unmeasured. Model-visible selected wire is byte-identical to the frozen comparison and fusion matches its pure owner. No source/query text or raw input/output was exported. The readback itself made zero provider/model/SQL calls or collector writes; the earlier replay emitted its actual new trace and is not a fresh Live retrieval or heldout quality claim. Langfuse returns the versioned canonical native-signal JSON as a structured metadata array; comparison verifies its complete typed canonical content.

[Actual R2 decision readback](actual-r2-collector-readback.json) separately matches **424/424 immutable recorded observations** from one completed heldout query's eight arms, under its actual HTTP response trace ID. This is explicitly delayed export of the original recorded metadata: no retrieval, selection, SQL or model operation was rerun. All 400 candidate decisions, eight context parents and 16 query-analysis/facet observations match exact IDs, parent/scope links and metadata; no duplicate, missing or unexpected observation or raw input/output was present. The four serialized-budget arms contain 27 measured and 173 unmeasured trial costs; source-budget trials remain not applicable. This proof concerns those recorded decisions, not a new query execution or an assertion that every R2 backend span was exported.

### Useful cache workload and checkpoint replay

Two previously unattempted, admitted `judge_evidence` assessments in the canonical `cache-prefix-schema-v1` continuation completed successfully, sequentially, with the same authorized prefix and no independent-replicate namespace. The first reported 1,359 cached-write tokens and zero reads; the second reported 1,359 cached-read tokens and zero writes. Both retained their original physical receipts. Combined recorded estimated cost is **USD 0.01153614**, compared with **USD 0.0136290** without cache on the same observed categories: net **USD 0.00209286** saved, including the first request's negative creation saving. This is a two-request useful-workload observation, not a broad paid qualification or provider invoice.

An exact, checkpoint-only replay authenticated both saved successes with **zero new physical requests** and unchanged ledger bytes. The actual Live API and browser expose the same usage, savings and 2/2 coverage. Afterward the shared USD 20 authority has USD 4.22295214 known estimated cost, USD 1.191168 held uncertain reserve, USD 5.41412014 combined admission accounting, zero in-flight reservations and USD 14.58587986 uncommitted authority. The existing uncertain attempt remains held; no error was retried or rewritten.

The [paid-pair proof](paid-useful-cache-pair.md) and [explicit additive readmission](additive-readmission.md) preserve the original two-result/103-pending snapshot. The [completed continuation](useful-assessment-continuation.md) now authenticates **105 unique assessments / 109 logical rows**, with four exact duplicate context requests avoided. The original pass produced 103 successes and two 90-second timeouts. Exactly one prospectively approved retry for each timed-out case succeeded under the same input/model/deadline, resolving all 105 logical assessments through **107 physical attempts**. Neither original error nor its held reserve was overwritten or released; retries add no independent semantic-agreement observation. The frozen 0.4.3 wheel/caller and normal 32-control qualification remained isolated from the separately evolving 0.4.5 checkout.

The 105 usage-known successful calls record **USD 1.29915830**, against **USD 1.4759954** without their observed cache categories: **USD 0.17683710 net cache savings**. Evidence read hits are **64/73**; context read hits are only **6/32**, with another two timeout costs unknown. Twenty usage-known context calls report neither read nor write despite estimated eligibility; no provider-threshold explanation is invented. Both original timeouts retain **USD 0.884224** in total reserves, so the conservative target subtotal is **USD 2.18338230**. Exact replay/authentication made no new provider call. At the completion cutoff, all **593 shared attempts**, including 486 unrelated retained rows, account for **USD 6.35876274 known + USD 6.088192 held = USD 12.44695474** of the original USD 20 authority. Later work must use the live ledger, not this historical snapshot.

The six-family audit also records a bounded **raw model diagnostic**: 46/73 evidence occurrences are labeled merely topical; 14 formerly positive occurrences receive negative model grades. Its 303 selected logical positions have raw model outputs, with **35.64% model-labeled useful** and **19.47% direct** evidence. Thirty-three of 36 logical contexts are model-labeled sufficient; mean required-fact coverage is **94.44%**. Runtime/receipt validation does not admit every model judgment as gold. The latest canonical owner separately confirms **69/73** candidate judgments and retains **four source disputes**; affected positions in its primary model-label view remain unknown. Its two operational recovery observations remain accounting-only in the primary 0.4.5 quality view. Original grades, disputes, receipts and the completed 105 logical resolution view are preserved separately. No full OPEN gold set or passing release gate follows. Exact annotation/token coverage is reported below.

A separate [source-derived score layer](source-adjudicated-score-diagnostic.json) now
uses those 69 confirmed judgments and four already authorized source decisions without
replacing the disputed model labels. It gives **120/303 useful selected occurrences
(39.60%) and 59/303 direct (19.47%)**, with no unknowns in this bounded secondary layer.
The [independent review](source-adjudicated-score-independent-review.json) reauthenticates
all 202 existing source-review chains and independently recounts these positions;
11 contract tests pass. Canonical primary metrics still retain 291 known /12 quarantined
positions and unavailable point precision. These are distinct label views of identical
retrieval outputs, not a retrieval improvement, token-level usefulness measurement,
new model agreement or full OPEN qualification.

The [authenticated cache-cohort recount](cache-cohort-metrics.json) and [independent review](cache-cohort-independent-review.json) refine the weak context result. All 32 successful contexts report v3 eligibility, under 18 keys. Fourteen same-policy/key pairs have complete reservation-to-settlement envelopes shorter than 30 minutes: six later-settled calls report reads and eight report neither category. Twenty no-read/no-write contexts have estimated reusable prefixes of 1,113–1,161 tokens. Participating context calls report 1,070–1,098 cache-category tokens; these counters are not exact server-rendered prefix lengths. Eight context pair envelopes overlap, so settlement order cannot establish that an earlier cache write was visible at the next actual send. All 73 evidence calls report cache participation. These observations do not establish a provider threshold, tokenizer correction, routing, expiry or eviction cause. No padding, invented timing or additional provider call was used.

The [latest canonical owner overlay](current-source-review-overlay.json) and
[native reuse inventory](latest-owner-reuse-inventory.json) supersede the old discovery
blocker: the 0.4.5 schema namespace and finite financial registration of both operational
recoveries now exist. The completed 593-row owner snapshot admits 101 source families /
303 language variants and contains 192 confirmed pooled judgments, ten blocked, 1,031
missing and eight operational errors out of 1,241. Outside our target, 123 evidence
judgments are already confirmed; all 1,168 outside occurrences must not be described
as new purchases. The owner authenticates 64 distinct baseline context producers,
34 outside the target, across their recorded runtime strata. Outside logical baseline
contexts separately retain 512 missing, 15 blocked and ten errors. Native owner reuse
does not automatically transfer these results into another runtime/rubric. The older
inventory and its USD 21.16 scenario remain historical, not current required spending.

### Retrieval

The [matched report](../context-selection-2026-11-29/report.md) and metrics cover 306 OPEN queries, 261 answerable variants and 18 arms using identical candidates/budgets. At the historical 4,096 source-token budget, complete contexts remain **246/261**. Top-50 candidate ceiling is **255/261**, demonstrating remaining retrieval/selection loss. Full serialized budgets are distinct: the 4,096 serialized-token control retains **242/261**, not 246. Skip-overflow uses more tokens/unjudged content without an all-facet gain. No promotion or holdout claim follows.

The stricter containment correction cannot change the recorded matched outcomes because all prior arms reported zero containment exclusions. Historical run hashes remain unchanged; the independent review records the final implementation hash separately.

A separate [source-diversity experiment](../context-selection-2026-11-29/source-diversity-report.md) adds eight matched arms and 2,448 independently verified packs. Rank-stable source round-robin increases source diversity but reduces complete contexts at 4,096 source tokens from **246 to 217/261**, with three gained and 32 lost variants. Its result is NO-GO; source diversity is not a substitute for useful marginal evidence. That report's coverage inventory predates the subsequent experiments below. No gold labels enter selection and no policy is promoted.

The [query-term marginal comparison](../context-selection-2026-11-29/query-marginal-report.md) freezes another 3,672 packs and two relevance weights. It has small budget-specific gains and losses, without a consistent winner. The [native lexical/fusion and indexed-neighbor comparison](../context-selection-2026-11-29/complementary-retrieval-report.md) contributes 7,344 verified packs. OR/RRF/clause arms regress; neighbors recover three missing facet observations but lose six others under the same candidate cap, leaving complete contexts unchanged. All remain inactive NO-GO alternatives. Original-query lineage, native query-local ranks/scores, source identity and finite omission reasons are retained.

The independently frozen [compact citation wire](../context-selection-2026-11-29/compact-wire-report.md) changes only serialization. Across 2,448 packs, complete OPEN contexts improve **223→236/261** at 2,048 serialized tokens and **242→245/261** at 4,096, with no paired losses. Source-content controls remain 240/246. Whole evidence text and full provenance sidecars remain unchanged; canonical wire/catalogue binding is verified. The 93.87% result at 4,096 remains below the unchanged 95% gate. This factor alone proceeds to independent holdout evaluation.

### Independent holdout recovery and execution

The earlier statement that the holdout was absent was an incorrect path finding. The existing immutable local-v2 delivery was found and independently authenticated: 103 original sources, all seven delivery members, 85 authority digests, 225 frozen members and 549 unique original locators. The [handoff](holdout-handoff.json) records 630 R2 cases from 210 families/22 sources and 627 ANSWER cases from 209 families/50 sources, balanced EN/RU/UK, with zero cross-split source/family/normalized-question overlap. No replacement questions or references were invented, and labels are withheld from the retrieval optimizer.

The [completed actual R2 comparison](../context-selection-2026-11-29/holdout-wire-report.md) uses a separately owned disposable database, the existing qualified embedding profile and original ingestion/source mapping: **22 sources, 852 READY embeddings, 630 Dense50 queries with exact SQL-oracle agreement and 5,040 immutable packs**. All predictions froze before labels were loaded. The interrupted run's 423 unscored artifacts remain separate; the fresh run uses an explicitly declared diagnostics-only amendment, with [21,420 OPEN packs and complete counter-call sequences independently verified unchanged](decision-codec-independent-parity.json). The owned database was removed after execution; the main database was unchanged.

On **453 answerable variants** from the heldout population, complete contexts improve **344→368** at 2,048 serialized tokens and **391→395** at 4,096, with 24/four gains and zero losses. Source-content controls remain identical at 382/409. The 177 no-answer variants stay outside fact-coverage denominators and do not acquire invented answerability decisions. Original/indexed all-facet coverage is 453/453, Dense50 is 448/453, and compact 4,096 context coverage is **87.20%**, below the unchanged 95% gate: the decision is **NO-GO for promotion**. This localizes most remaining loss to selection/budget rather than missing original text. Observed wire efficiency is a real improvement, not a passing retrieval release gate. The untouched ANSWER population remains a separate answer-quality release gate.

An independent [ranked-fact recount](../context-selection-2026-11-29/ranked-fact-cutoff-metrics.json) further separates that loss: complete coverage at ranks 1/5/10/20/50 is **259/379/415/436/448 of 453**, before context budgeting. Every actual 4,096 serialized pack is verified within its original top ten. The first-loss chain is therefore 453 original/indexed →448 Dense50 →415 rank-ten ceiling →391 full wire /395 compact wire: five candidate, 33 rank-cap and 24/20 budget losses. Required-fact instances separately lose 5/42/36 or 5/42/30. No retrieval, selector, SQL or provider call was repeated; this attribution changes no policy or gate.

### Actual generated answers and independent source review

Six predeclared OPEN cases, one per domain and two per EN/RU/UK language, completed
using the existing Responses ChatGenerator, strict claim/citation output and the
frozen eight-whole-occurrence compact context at 4,096 serialized tokens. References
remain evaluator-only. Their canonical generation cost is **USD 0.07119310**.
[Actual collector readback](generation-collector-readback.json) matches all **6/6
GENERATION observations**, including 40 native accounting/usage/correlation fields
per observation, with no raw input/output, duplicate, missing or extra observation.
The verifier made no provider call or collector write.

Independent coding-agent review of all 15 material generated claims against originals
and actual cited context finds all 16 required fact instances present, but only five
of six answers fully supported under exact scope/unit checks. The literary answer
adds an unstated currency twice, violating its frozen unit constraint despite correct
primary amounts. This is a retained generation failure. A supplementary Kubernetes
claim is supported by both the cited context and full pinned original, but lies just
outside the originals-only evaluator excerpt. That frozen view remains incomplete;
the separate full-original proof does not repair or replace its paid judgment. Actual
source-only/context-only paired assessments and noise/abstention diagnostics are being
completed. These six OPEN cases cannot qualify the untouched ANSWER population.

### Prepared continuation and actual concurrency barrier

The remaining six baseline judge views retain their original plans. A separate,
prospectively frozen 13-case diagnostic has twelve oracle-evidence whole-occurrence
controls at nominal 0/10/20/30% **added** irrelevant source tokens, plus the existing
corpus-relative no-answer regression over its actual eight retrieved neighbors.
Three languages are represented in the noise controls; references remain evaluator-only.
All 18 possible distractor occurrences were read in full and checked against questions,
facts and pinned original/projection mappings. Actual chosen ratios are within two
percentage points of their declared targets; whole distractor identity also varies.
Zero added noise does not certify every control token useful. Neither this small
cohort nor a nearby ratio can pass the separate population semantic-noise gate.

All 13 native SDK wires were independently reproduced offline. A confirmed restart
defect was corrected before payment: failed generations now retain two NOT_EVALUATED
judge views instead of raising on a missing generated payload, and retained judge
errors produce WITH_ERRORS. Dedicated controller-resume tests and exact 13-wire parity
pass; the unexecuted original preparation is preserved. There have been **zero paid
noise/abstention calls**. At most 13 generations and 26 paired assessments are prepared,
with no automatic retry and no larger financial authority.

The original 598-row financial boundary is immutable. At the observed 665-row cut,
the answer caller owns twelve new captures (six generations and six judge views).
Another producer has added 55 foreign attempts: 47 have registered native financial
proofs, with eight more completed-known rows awaiting registration. This is a moving
ownership barrier, not a provider rejection, exhausted context or permission to discard
charges. Finite closed-row verification permits incremental proof without claiming
global readiness; every still-unregistered row continues to stop the next call.
All charges and unknown reserves remain in the same USD 20 ledger. Historical
source locators were explicitly superseded with exact archived bytes and pinned
predecessor history; no foreign source file, old receipt or inference body was changed.
The queued six-view continuation and source-pinned diagnostic are concrete and ready
for coordinated execution once the shared producer queue permits a valid current cut.

The subsequent no-call handoff captures **677 shared rows**, ledger SHA-256
`345cf802071fcc22ffeb9201086e3c614e18af15ed2edf33b0412666de2eb253`:
**USD 7.52516292 known + USD 10.551552 held = USD 18.07671492**, leaving
USD 1.92328508 at that observation. It retains eight disjoint native annexes covering
55 foreign rows, without claiming all later rows owned or semantically admitted.
This is a dated capture, not a fresh budget or global execution approval; additional
concurrent attempts can change availability. All completed owned results are preserved.

## Validation

### Exact context-span token diagnostics

The [authenticated span-token metrics](context-span-token-metrics.json) map all **339 actual span annotations** from **32 unique validated contexts / 36 logical rows**, including the two explicitly resolved retries. Original input/result bytes and independent producer authentication are bound by hash. The existing offline `o200k_base` encoding supplies exact token bytes; verified Unicode quote coordinates map to UTF-8 byte intervals. Same-kind overlaps merge once. Unannotated text, partial token boundaries and conflicting labels remain unknown. This measures recorded annotations and never admits a new judgment.

Of **73,617 source-occurrence tokens**, **10,071 (13.68%)** have a wholly assigned model annotation: 3,553 useful, 4,254 irrelevant and 2,264 redundant. **63,546 remain unknown**, including 284 boundary tokens. Consequently strict whole-context useful/noise/duplicate shares remain unavailable; the report supplies conservative annotation-derived bounds, not exhaustive source-qualified precision or a statistical confidence interval. Whole-chunk grades never fill the unannotated remainder, and existing candidate/source disputes are not resolved by token counting. An [independent byte-mask recount](context-span-token-independent-review.json), using a different implementation, matches all 32 contexts, annotation intervals, native token counts and arithmetic. Eight focused tests cover Unicode/emoji, actual pinned encoding, ordinary special-token spellings, exact source hashes, ambiguity, overlap, boundaries and empty context. No provider/model/SQL call or holdout access was needed.

- Final configured Workbench backend after query/context/fusion and canonical generation-usage tracing: **1,481 passed, 225 conditional skips**, zero failures, 144.01 seconds. Ruff check/format and strict mypy pass for **193 files**. The earlier 1,393-test active-export/candidate slice and overlapping focused checks are historical subsets, not added to this count.
- Workbench frontend: **451 tests passed**; typecheck, Prettier and script syntax passed. Production rebuild through `start.ps1 -RebuildAll` restarted only this checkout's application workers, reusing database/model containers.
- Browser: real primary Live view retained equal 924.1875px desktop panel heights at 1440/1292px and no horizontal page overflow at 390px. New cache/composition/quota disclosures were initially collapsed, opened with real controls, and retained the operator's ten removed labels as absent. The design detector returned `[]`.
- MAF before protected-capture extension: **268 tests passed**, strict mypy, Ruff/format and unchanged 32-control offline preflight passed. Installed editable metadata was explicitly refreshed to 0.4.3; merely editing `pyproject.toml` had left 0.4.2 installed. After protected capture, offline replay and privacy regressions, the full MAF suite reports **289 passed, 1 POSIX-only skip on Windows**; `hatch run check` and `hatch run types` pass. Final wheel and sdist contain the byte-exact protected-capture module. Independent focused capture/replay verification also passed (**20 passed, 1 POSIX-only skip**) before the final expanded full run.
- Fresh checks of the separately evolving **current main MAF 0.4.5** also pass: `hatch run test` reports **349 passed, one POSIX-only skip**, 15.84 seconds; Ruff check and format pass for 43 files with cache disabled; `hatch run types` passes for 28 source files. These checks do not replace the isolated 0.4.3 producer qualification or reclassify either runtime's paid observations.
- Selector: **25 focused tests**, Ruff/format/mypy passed after the independent source-interval correction; broader retrieval checks had 63 passes and two configured database skips. Independent serialization checks covered 5,508 packs.
- Protected evaluator and HTTP compatibility: **339 tests passed in the final unified run**, including runtime-arm lineage, opt-in capture, independent namespaces, cache-only budgeting, additive source-bound readmission and the one-time missing-v3-policy projection correction. Scoped caller Ruff E/F/I, formatting and owning application lint/type checks passed. Overlapping earlier 273/91/309-test subsets are not added to this count.

The final frozen caller/HTTP check supersedes that earlier 339-test slice: **382 tests passed**, comprising the same 339 selected nodes under captured current test contracts and 43 source/deployment/error guards. Strict markers, unchanged v12 source bytes and normal 32-control qualification pass before and after, with zero provider calls. An earlier 338-pass/one-failure run and targeted pass remain preserved. Its shared test fake clock could expire a waiter before both reservations; the corrected fixture retains exactly two admitted/persisted reservations and the bounded third-refusal assertion. Provider/runtime logic and financial gates are unchanged.

Backend conditional skips are not passed database/TEI integrations. The actual independent R2 execution above is separate from these engineering checks. No full Haystack library suite, production-load qualification or complete corrected OPEN semantic audit is inferred. No paid UI/model qualification campaign ran.

## Remaining acceptance gates

- Actual v3 cache creation/reuse is demonstrated on the two useful missing assessments above. Broader workload hit rate and savings remain workload-dependent; this observation does not qualify the complete dataset audit.
- The useful continuation is complete. The [latest native OPEN reuse inventory](latest-owner-reuse-inventory.json) authenticates existing confirmed results rather than assuming all outside occurrences need repurchase. It still retains 1,031 missing evidence judgments and 512 missing outside logical baseline contexts, plus blocked/error outcomes. Missing-evidence cost alone is approximately USD 6.21 under the old observed-mode mean; this excludes missing contexts, new source derivations, retries and generation and is not a price guarantee. The earlier [full inventory](remaining-open-inventory.json), USD 21.16 scenario and USD 7.55 availability are explicitly historical. No full-audit PASS is inferred or budget increased.
- The frozen independent R2 comparison is complete and records a wire-efficiency gain with a failed 95% release gate. Retain NO-GO and existing defaults; no heldout-driven tuning or lower threshold follows.
- Calibrated useful-evidence precision, semantic redundancy/density and complete generated-answer/faithfulness/citation/cost metrics remain unqualified. The protected generation/scoring harness requires actual useful calls and exact source/context/claim bindings before evidence is admitted.
- Query-clause, lexical marginal ranking, native fusion and indexed-neighbor modules now exist. Semantic marginal information, qualified multilingual semantic analysis and targeted sufficient-evidence retrieval are not implied by these bounded lexical/structural proxies.
- Query-analysis, context assembly and per-candidate fusion execute through the existing recorder, with actual serialized trial deltas, containment targets, native query/rank/score provenance, deduplication and output-cap reasons. Their controlled-replay collector readback passed. Real generation instrumentation and its collector evidence remain distinct from those earlier search/agent/context proofs.

## Changed owners and reused logic

- `apps/maf/`: cache selector, typed observations, runtime/CLI, new `rejected_outputs.py`, regressions and operator contracts. Capture reuses the existing local-file guards; replay reuses the existing schema and evidence validators.
- `apps/workbench/agents/operations.py`, `contracts/schemas.py`, `api/openapi.json` and their tests: canonical financial validation, signed aggregate coverage and missing-v3 compatibility. Existing deduplication, tariff observations and exact-decimal amount helpers remain authoritative.
- `apps/workbench/observability/`: existing exporter/worker, runtime `tracing.py` and tests; `retrieval/diagnostics.py`, lexical/Dense wiring and `start.ps1`: bounded candidate metadata and active immutable delivery reuse the current recorder, sink, ACK cursor and lock.
- `apps/workbench/observability/decisions.py`, `provider_usage.py` and the existing operations normalizer: finite query/context/native-fusion decisions and safe canonical physical-generation categories. Raw call objects never enter retained stage records. The existing financial normalization and hashed journal projection are reused, including unknown cost and contradictory supplementary-savings rejection; no second pricing calculation is introduced.
- `apps/workbench/web/`: API types/decoders, event/spend components, new `AgentCallDiagnostics.tsx`, tests and README. Existing panel/facts/disclosure styles and server-owned arithmetic are reused.
- `apps/workbench/retrieval/context_selection.py` and tests: inactive bounded packing/provenance seam. Protected OPEN replays reuse saved captures, the tokenizer, source-fact scoring and family-clustered statistics.
- Existing ignored `.local/evaluation-holdout/quality-check/rag_quality/`: caller bridge, request/plan identities, audit/dispatch/runtime-arm/report owners and tests. Result reuse, independent namespaces and explicit readmission extend the original checkpoint, physical receipt and aggregate-budget mechanisms; private payloads and evaluator artifacts remain local.
- Existing MAF/DATASET/EVIDENCE/OPS tasks, project map, implementation order, architecture/UI documentation, one combined release note and the narrowly allowlisted sanitized evidence in this directory were updated together. No new task specification was created.

## Compatibility and rollback

The ordinary lexical/Dense API, corpus generations and retrieval defaults are unchanged. Old v2 journal records and frozen producers remain readable; MAF cache policy v3 has a distinct binding and continuation arm. The canonical financial ledger retains uncertain reserves and disallows hidden retries. UI rollback removes optional projections without deleting history. The context selector is inactive and can be removed without reindexing. New protected artifacts stay with their existing local owners; no private source data or credentials enter this report.
