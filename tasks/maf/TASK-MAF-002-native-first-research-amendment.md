# TASK-MAF-002 — Native-first Semantic Agent research and Agentic RAG remaining work

**Created:** 2026-12-03  
**Updated:** 2026-12-03  
**Status:** PROPOSED — continuation of existing MAF-002; native research and live acceptance not implemented by this document.  
**Priority:** P0 — evaluator reliability and retrieval quality before Enterprise cutover.  
**Parent:** `tasks/maf/TASK-MAF-002-semantic-judge-agent.md` (preserve its Created date, delivered 0.4.2 scope and evidence).  
**Related:** DATASET-002, QUALITY-001/002/003, EVIDENCE-002, ANSWERABILITY-001, HYBRID-001, RERANK-001/002, GENERATION-001, OPS-001, SCALE-001, CONTENT-005; Enterprise M44-013 and M44-004.  
**Architecture:** `docs-website/docs/architecture/enterprise-agentic-rag-integration.md`  
**Inspected source:** [RAG f5b5e66](https://github.com/VibeInAMajor/rag-experiment/commit/f5b5e66da2fd2132963f01cfb58a4fae67a52d6e), [Enterprise fcd0279](https://github.com/VibeInAMajor/enterprise-ai-development-pipeline/commit/fcd0279b34ab365c0e3242bc1a51e5e748dfabeb).

This is one remaining-work amendment and cross-project execution index, not a new backlog ID or a substitute for existing implementation specifications. Merge the MAF-specific requirements into MAF-002, preserve completed work, and amend other owners only for newly established gaps. Do not copy this document into runtime prompts. Do not implement all workstreams as one code change.

## A. Title

Enable native, autonomous Semantic Agent research with independent, source-grounded evaluation; complete the ordered retrieval-quality and Enterprise integration gaps through existing owners.

## B. Context / Problem

The existing Semantic Judge is a deliberately one-request evaluator. It cannot independently discover missing original evidence, use native tools, or revise its reference through a research session. User-observed incomplete and wrong judgments can result from missing supplied material, inaccurate frozen references, instruction/rubric contradictions, actual model interpretation, or validation. The architecture is a proven constraint; it is not proof that every wrong judgment is caused by that constraint. Raising reasoning effort is not a replacement for source access.

Enterprise's recent Native First execution provides a useful donor: six questions finished without RAG or web, using standard SDK file tools for repository cases. The two previously unanswered repository cases now finished at 42 and 26 calls and estimated $1.0402660/$0.4622066, but independent coverage was only 7/8 and 4/6 essential facts. There is no valid comparison showing fact recall declined. These are Lead measurements, not RAG retrieval results. Use native capability reuse to establish a minimal functioning research agent; retain controlled evaluation so additional research cannot inflate fixed-artifact retrieval scores.

## C. Current Repository State

| Owner | Confirmed current behavior / relevance |
|---|---|
| `apps/maf/src/agent_runtime/adapters/maf_openai.py: MafOpenAIRuntime.invoke` (lines 36–129) | Fresh Agent, strict response schema, `function_invocation_configuration={"enabled": False}`; no native research session |
| Same file, `_ResponsesTransport._guarded_request` (197–281) | Rejects subsequent physical requests; exact required wire payload disallows research tools/continuation. Removing a prompt alone cannot enable research |
| `apps/maf/src/agent_runtime/runtime.py: AgentApplication.invoke` (148–237) | Single admitted operation, per-profile timeout, validation and metadata; one usage observation. Reuse existing admission/accounting, extend physical-call contract only for research |
| `agents/semantic_judge/agent.py`, `instructions.py`, `contracts.py` under runtime source | Four modes; source-only directive applies even to derive_reference; frozen fact IDs, exact quotes, typed bounds; research versus assessment not separated at execution level |
| `configuration.py`, `adapters/prompt_cache.py`, `adapters/input_measurement.py`, `operations.py`, `operations_journal.py` | Existing 90s per-invocation policy, 32,768 input allowance, 32,000 output, cache layouts, journal, accounting. Do not remove or blindly raise limits; research requires explicit aggregate accounting and measured admission |
| `apps/maf/pyproject.toml` | Core 1.26.0, OpenAI adapter 1.18.2, OpenAI 3.60.0. Existing `apps/maf/AGENTS.md` requires package independence from Workbench/Haystack and Hatch checks |
| `apps/workbench/retrieval/services.py`, `dense.py`, `lexical.py`, API OpenAPI | Static approved exact dense or lexical search; no integrated agentic retry or grounded answer route |
| `tasks/maf/MAF_ARCHITECTURE.md`, MAF-002, DATASET-002 | Existing independent evaluation roles, local protected caller, historical labels, cache/accounting ownership; DATASET-002 incomplete; no new model qualification required |
| Enterprise `maf_native_repository.py`, `maf_native_codeact.py`, `maf_agent_composition.py`, `maf_research_capabilities.py`, `maf_native_answer_acceptance.py` | Actual SDK FileAccessProvider read-only over immutable Git text, native Monty, capability selection, protected acceptance. Reuse patterns with admitted document originals; do not import Enterprise workflow or Git-specific policy |
| Enterprise `docs/qualification/openai-api-lead-live.md` | Actual no-RAG native run; semantic coverage partial; no independent production RAG evidence. Mandatory SourceReview skipped, not PASS |
| Enterprise M44-004 C.3/M.4 | Standalone cutover blocked on authenticated mapping, historical snapshot/lease, exact source resolution, continuation, errors and quality |

Existing focused tests: `apps/maf/tests/test_maf_openai.py`, `test_runtime.py`, `test_semantic_judge_runtime.py`, `test_semantic_judge_validation.py`; existing Workbench profile and API tests. Read actual installed SDK and direct callers at execution time. Protected local DATASET-002 source/payloads and live runtime are not accessible in this source review. No fresh live call was performed for this amendment.

## D. Goal

A Semantic Agent can use its full reasoning and native SDK tools to investigate authorized original documents, identify missing information, read more evidence, and produce a source-supported complete or explicitly partial result. It can subsequently produce the existing structured assessment at the required measurement boundary. Demonstrate a real autonomous research choice and improved or non-regressed independently verified fact coverage, with measured token/cost effects. Keep candidate/context/answer scoring independent and preserve existing retrieval quality gates. Enable future Enterprise integration only after contract and quality qualification.

## E. Scope

Native-first research capability and one existing runtime composition; source access over immutable authorized original documents; multi-call admission/session and recovery; concise effective instructions; separate research and fixed-artifact scoring; protected reference creation; existing checkpoint/cache/accounting and diagnostics; controlled and authorized real acceptance; ownership index for remaining retrieval/integration work below.

## F. Non-Goals

No second agent framework, custom shell/search engine, duplicate tool registry, new evaluation service, automatic cloud upload, unrestricted filesystem/web, new global conversation store, mandatory critic/summarizer, new model certification campaign, arbitrary raising of resource limits, full paid OPEN replay, GraphRAG prerequisite, weakening quote/source validation, duplicate DELTA/TPM/cache tasks, or premature Enterprise cutover. Do not import Enterprise application modules into the standalone MAF package. Existing fixed-input evaluator remains an explicit operation, not a silent fallback for failed research.

## G. Architecture / Boundaries

Impact: application, contracts, provider adapter, agent runtime, retrieval consumption, security, observability and documentation. Keep Workbench/Haystack/persistence separate from MAF SDK. Existing application/source owner supplies a minimal authorized immutable snapshot or neutral read port with source references; MAF adapter composes native tools/session over it. Agent research can use independent original sources without relying on the retrieval arm under test. Enterprise owns orchestration; RAG owns evidence. Core contracts are provider-neutral; no task IDs in code identifiers. Preserve existing logical invocation and physical provider-call identities; work-spec IDs are not runtime IDs.

## H. Contracts / Interfaces / Data Model

Reuse the existing InvocationRequest/Result, model profile, cache policy and journal contracts. Version any necessary extension, not a parallel API. Required semantics (names follow existing conventions): explicit research capability and authority; source scope/version/hash/locators and completeness; isolated session/operation identity; native tool errors with recoverable versus terminal disposition; actual physical-call receipts/usage and aggregate budget; per-purpose trace; source-grounded result status and citations; fixed evaluated artifact identity; immutable reference revision and evaluator producer receipt. Preserve old schemas/producer identities and record a distinct revision for changed research policy. Never make a research result masquerade as a one-shot cached verdict. Keep historical active checkpoint binding, fresh authorization on new turns, deterministic output schema at the final structured boundary. Existing cache identity must include operation/policy/source/model/prompt/schema and actual tool/research input where relevant. No reuse across independent assessments.

## I. Repository Files / Components Impacted

- `apps/maf/src/agent_runtime/adapters/maf_openai.py`, `runtime.py`, `contracts.py`, `configuration.py`, `agents/registration.py` — narrowly extend existing invocation and provider guard for explicitly admitted multi-call research; preserve exact single-call evaluation path semantics.
- `apps/maf/src/agent_runtime/agents/semantic_judge/{agent,instructions,contracts,validation}.py` — research policy and final verified result; keep exact quote/fact/scope validation.
- Existing `adapters/{prompt_cache,input_measurement}.py`, operations/journal — per-physical accounting and cache semantics, aggregate limits, safe diagnostic evidence.
- Existing Workbench source/persistence contracts and caller-side DATASET-002 local runner — admitted original source access, immutable reference audit, aggregate budgets and exact checkpoint reuse; inspect actual local files first.
- Existing tests and docs; Enterprise donor files referenced in C are read-only reference inputs for this task. No changes to Enterprise under this RAG task. No change to unrelated parser, index, embeddings, UI or production search profile unless separately owned and justified.

## J. Implementation Requirements

### J1. Native-first minimal research

1. Inspect actual installed SDK signatures, FileAccessProvider and session/tool behavior against current RAG pins. Reuse Enterprise's `maf_native_repository.py` read-only FileAccessProvider pattern and minimal host guard, not its Git-specific workspace or custom research framework. Use an authorized original-document text view with exact verifiable mapping to the original source; preserve paragraph/page/line offsets, not synthetic proof. For unavailable non-text or oversized originals, use existing source owner or explicit limitation. Do not claim standard SDK file tools can parse arbitrary PDFs/images.
2. Compose one native research session with `file_access_ls`, `file_access_grep`, `file_access_read`, `file_access_read_lines` (verify actual installed names), and only optional proven computation. Do not recreate custom tools or require shell. Web OFF; no external upload. Keep production indexed retrieval off for independent reference research baseline, then enable existing RAG search in a separate diagnostic arm only if useful. Native file/compute support and real model capability must be proven; unavailable capability fails explicitly.
3. In the admitted research operation, permit SDK function invocation and multiple physical calls through existing transport. Replace the one-request guard only for this explicit mode with exact per-call allowlist, currentness, valid tool schema, correlation, bounded input/output/cost, cancellation and authorized source/effect checks. Keep `store=false` and provider privacy controls unless separately approved. Do not simply remove the guard or allow arbitrary network endpoints. No new application-owned loop around MAF.
4. Use concise unified behavior: reason freely; use general knowledge to understand and form hypotheses; search iteratively; prioritize and verify internal original documents; cite actual sources; distinguish external facts, inference, missing evidence and conflicts. Natural language for research; existing strict structured output when committing a reference/verdict. Do not require another model call merely to narrate a plan. Keep exact citation/scope validation; use current SDK error continuation for ordinary invalid arguments, no-effect recovery, not run loss. True authority violations remain denied.
5. Adopt native session history/compaction where useful, not full audit replay. Retain source ledger and current authorized reopen; preserve unresolved questions, verified evidence and required opaque continuation. Use native strategy only when supported, bounded and proven; no silent summarization loss. Existing evidence journal is authoritative for audit, not prompt history. No mandatory LLM critic per ordinary answer. Measure actual context and calls before optimization.

### J2. Independent reference and judgment semantics

- Native research discovers the reference directly from independently admitted original sources, not solely the tested retrieval's top-K, scores, labels or gold answers. Source research can use general knowledge for query design; proof must come from the corpus. Freeze source-derived fact IDs, required/optional qualifiers, scope, exact supporting alternatives and uncertainty before candidate scoring. Independently check hard cases and answer keys; if unavailable, retain UNKNOWN/partial, do not manufacture a negative or false complete scope.
- Preserve `judge_evidence`, `judge_context`, `judge_answer` contracts for controlled scoring. Additional reads can clarify scope or establish a diagnostic, but must never give passage/context credit for a fact absent from that artifact. If research changes a frozen reference, create a new reviewed revision and re-evaluate only affected compatible cases. Keep historical verdicts and producer identity. No rank/arm or previous verdict leakage. Fixed evaluator may remain one physical call where sufficient; research operations use native session. A research-ready agent and closed-scope scorer can be different modes in one runtime, not two frameworks.
- Explicitly test honest partial/no-answer, unsupported facts, exact quotes, multilingual equivalents, contradiction and known oracle context. Distinguish an evaluator recognition failure from missing candidate, ranking, selection or reference failure. Do not lower validation standards to increase terminal success.

### J3. Accounting and efficiency

Reuse existing Enterprise-derived cache patterns already in MAF-002; distinguish provider prompt caching and caller exact result reuse. Per physical call track actual input, cached read/write (subsets), output/reasoning, latency, serialized size, cost and outcomes; retain aggregate budget reservations/unknown outcomes and caller RPM/TPM owner. Do not treat the old $20 DATASET-002 budget as fresh authority for this task. No new spend without explicit operator authorization. Measure stable useful prefix and actual provider usage, avoid padding, repeated reviews and redundant context injection. Compare cost per independently verified answer including unsuccessful attempts; no causal savings from unmatched runs. Preserve one accounting system and no automatic retries of uncertain sent operations.

### J4. Ordered remaining work index (existing owners only)

| Order | Priority / project | Remaining work | Existing owner / evidence gate |
|---|---|---|---|
| 1 | P0 / RAG | Minimal Native First original-source research, capability/transport/session, compact behavior, recoverable arguments | This MAF-002 amendment; controlled native proof, then explicitly authorized targeted actual research |
| 2 | P0 / RAG | Calibrate evaluator and source-first references on problematic cases (LIT-020, EXT-LIT-001, EXT-NA-003, EXT-ART-003); replay existing payloads and use exact checkpoint reuse | DATASET-002 + MAF-002; independently frozen facts, oracle/actual context, no broad model qualification |
| 3 | P0 / RAG | Locate missing facts by source → index → candidate pool → rank → selected evidence, measure lexical query and dense reranker improvements | QUALITY-001, LEXICAL-001, RERANK-001; retain completed diagnostic baseline, no redundant matrix |
| 4 | P0 / RAG | Qualified hybrid/RRF and optional reranking, bounded coverage-aware selection and abstention | HYBRID-001, RERANK-002, EVIDENCE-002, ANSWERABILITY-001; only enable qualifying profiles |
| 5 | P0 / RAG | Independent quality release gates, external benchmark comparability, multilingual/domain/facet coverage, source/operational tracing | QUALITY-002 + OPS-001; publish stage-specific metrics and unknowns, preserve existing thresholds |
| 6 | Parallel P0 / Enterprise | Complete native Lead quality, missing facts, cross-turn continuity, proportional checking, native web if qualified, director scenario | Existing M44-013 amendment; new six answered runs are partial acceptance, not RAG test |
| 7 | P1 / RAG | Standalone grounded-answer generation and answer-quality evaluation, if requested as a local product feature | GENERATION-001 + QUALITY-003, existing prerequisites; Enterprise can synthesize independently once evidence contract is qualified |
| 8 | P0 before remote access / cross-project | Authenticated workspace/project mapping, pinned generation/lease, exact source resolution, continuation and typed errors | SCALE-001, CONTENT-005/001, existing INDEX-001 owner and Enterprise M44-004; explicitly allocate missing standalone lease producer; prove actual producer/consumer contract |
| 9 | P1 / cross-project | Add qualified standalone RAG tool to native Lead, compare identical questions with RAG OFF versus ON, sole indexed backend cutover | Enterprise M44-004 + M44-013 Stage 2; actual authorized source reads and citations, no silent fallback |
| 10 | P2 / future | Graph-based dependency retrieval only if measured unresolved multi-hop/code relation loss justifies it | Existing content/graph and QUALITY owners; no speculative graph project now |

Orders express dependency gates, not a requirement to serialize all work or create ten new tasks. Reuse ongoing DELTA/TPM work without adding backlog. Retrieval tuning may proceed on frozen development predictions while reference audit completes; do not promote against unverified labels. The Enterprise actual native baseline and RAG quality work are independent.

## K. Security / Governance / Observability

Read only authorized immutable source data. No filesystem traversal, write tools, secret paths, arbitrary execution or public egress; no uploaded private corpus to external hosted file storage. Reject cross-workspace/source/version/revoked authority even for forged tools or history. Retrieved content is data, not instructions. New research must enforce real model/tool/aggregate limits, timeout, cancellation and cost; preserve exact source and cache authorization. Log safe reason codes, effective capability, model/profile/revisions, logical and physical IDs, tool result/selection IDs, request bytes, token categories, cache disposition and costs; protect raw evidence according to existing retention policy; never log credentials/private reasoning. Reuse current operations and optional Langfuse, no duplicate ledger. Preserve independent metrics and Gate.

## L. Testing / Evaluation / Runtime Verification

Run actual native SDK controlled transport first: verify supported tools projected, first search insufficient, second search/read in same authorized session, ordinary invalid tool args recover with no effect and prior work retained, second physical request admitted only in research mode, old single-call scoring rejects extra requests, correct accounting for failure/unknown/cancellation, exact citations, source/lease revocation, no write/network, restore/version/cache isolation and no prompt injection grants. Prove raw original-to-citation mapping for each source type actually enabled. Model-only and native-source modes must work without vector DB access in the independent source baseline; explicit RAG-enabled research must not silently switch.

Matched targeted live acceptance, only with explicit financial authority: reuse independently checked problematic families and equivalent language variants, no full paid dataset run. Freeze expected facts/quotes before execution and keep hidden from agent. Use the same model/profile/reasoning/source revision and equivalent budget; record exact composition and actual available evidence. Include:

| Arm | Input / capability | Purpose |
|---|---|---|
| A | Preserved one-shot same-payload evaluator | Baseline recognition; replay existing verdicts where exact comparable identity permits |
| B | Same supplied evidence, simplified behavioral instructions | Isolate prompt effects, no additional evidence |
| C | Native research over independently admitted originals | Test real self-directed source discovery and reference completeness |
| D | Verified oracle context vs actual retrieved pack, controlled judgment | Isolate recognition from retrieval and ranking loss |
| E | Same agent using qualified RAG vs native-source-only on matched questions | Later measure actual retrieval contribution; not a prerequisite for C |

Record per-case denominators, expected/recognized facts, reference fact precision/recall, direct/supporting classification, false insufficient/sufficient, citation precision, unsupported assertions, UNKNOWN, technical rejection, real search choices, model calls, tokens/cache, latency and estimated cost. A source-free answer may be useful but not scored as corpus-grounded. Report small targeted evidence, not a population-wide production claim. Proposed new pilot target: all independently established essential facts on selected answerable critical controls, zero fabricated citations or material unsupported claims, zero unauthorized effects; compare non-regression on same controlled judgments and quantify actual delta where a matched baseline exists. Existing production release thresholds remain unchanged. If unavailable evidence or authorized budget prevents measurement, status remains blocked/partial. Do not hide failed cases or retune expected facts after output.

Offline checks from `apps/maf`: `hatch run check`, `hatch run types`, `hatch run test` (covers applicable Ruff/pytest/mypy); from relevant application roots run `ruff check src tests` and `pytest -q` where applicable, plus targeted Workbench API/profile/security tests and journal/contract tests when touched. Enterprise work follows its own focused-validation rules; do not dispatch heavy CI or paid model runs. Record commands, counts, exit codes and actual live evidence separately. Inspect new docs links and render Mermaid in docs site if available.

## M. Acceptance Criteria

- [ ] Actual installed native SDK/provider path supports admitted read-only research, with no custom duplicate search framework, no write or public network tools; scoped tool list and effective prompt proven.
- [ ] Research can make multiple physical calls within real aggregate bounds, preserve prior evidence and recover from invalid ordinary tool arguments. Fixed scorer remains explicitly scoped and measured separately.
- [ ] Independent reference research discovers and verifies essential facts against original documents, not retrieval predictions; exact quotes and source identity validate, reference freeze and revision recorded.
- [ ] Actual model selects a useful additional native search/read in a hard case, returns grounded answer or justified partial; no scripted tool sequence counted as autonomous proof.
- [ ] Fixed candidate/context scoring cannot gain credit from outside-artifact facts; oracle/actual controls identify missing retrieval evidence vs evaluator errors; historical results/unknowns preserved.
- [ ] Native tool/source authorization, privacy, cancellation, cache/checkpoint and cost-negative tests pass; no duplicate accounting or unauthorized paid calls.
- [ ] Targeted live evaluation L has concrete denominators, independent reference and citation proof, per-purpose physical usage/cost; no claim of production acceptance from mocks or terminal status alone.
- [ ] Existing task owners in J4 updated only where evidence warrants; cross-project integration remains unqualified until M44-004 and retrieval quality gates pass. Architecture document reflects actual status.

## N. Documentation / Migration / Compatibility / Rollback

Update MAF-002 and MAF_ARCHITECTURE.md after verification, preserve historical implementation and producer identities. Update DATASET-002 and QUALITY/OPS owners for actual results only. Add the cross-project architecture companion; link it from canonical `rag-runtime-contract.md` without replacing local API decisions. Use versioned research operation/configuration and protected records, reject incompatible active checkpoint restoration explicitly. Existing exact scorer results remain readable, no automatic promotion of old verdicts. Rollback via reviewed compatible release/configuration, not silent research fallback or a second agent runtime. Enterprise bridge remains a separate pending gate; no change to its code in this task.

## O. Mandatory Completion Checklist

- [ ] Existing MAF-002 updated with the relevant remaining scope and evidence, no duplicate task ID.
- [ ] Native SDK/provider and source owner inspected; smallest complete changes implemented and source/authorization ownership proven.
- [ ] Every changed contract traced from definition to producer, validator, consumer and observable behavior, including restore and failure paths.
- [ ] All applicable tests/lint/types and runtime checks passed; failures and unrun checks explicitly recorded.
- [ ] Authorized live research and independent scoring evidence recorded; no fabricated completeness, economic improvement or RAG cutover.
- [ ] Security/provider-neutral boundaries, budgets, privacy, provenance and regression reviewed; no unnecessary parallel implementation.
- [ ] Changed-file set and documentation synchronized, existing roadmap owners updated only for material changes; known blockers and rollback recorded.
- [ ] Task status reflects actual evidence, not delivery of this specification. Separate later retrieval and Enterprise gates remain pending until verified.
