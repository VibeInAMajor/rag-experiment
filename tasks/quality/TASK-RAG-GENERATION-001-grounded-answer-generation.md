# TASK-RAG-GENERATION-001 — Implement grounded answer generation over qualified evidence context

**Created:** 2026-11-24  
**Updated:** 2026-11-29
**Status:** Six source-bound OPEN answers generated and independently inspected; actual paired assessments and bounded noise/abstention diagnostics are in progress within the existing shared budget. Public activation remains BLOCKED on retrieval quality GO.
**Priority:** P1  
**Dependencies:** [QUALITY-002](TASK-RAG-QUALITY-002-retrieval-release-gate-and-regression.md) GO, [EVIDENCE-002](TASK-RAG-EVIDENCE-002-bounded-context-and-required-facet-coverage.md), [ANSWERABILITY-001](TASK-RAG-ANSWERABILITY-001-insufficient-evidence-and-abstention.md); separately qualify local generation model and shared hardware budget.  
**Repository snapshot inspected:** d6cba6580e308fbb37266b779dce5b6880309a44  
**Target:** tasks/quality/TASK-RAG-GENERATION-001-grounded-answer-generation.md  
**Implementation order:** [Quality roadmap](IMPLEMENTATION_ORDER.md)

## A. Title

Implement grounded answer generation over qualified evidence context

## B. Context / Problem

Finding evidence is necessary but does not prove that a model can synthesize a complete correct answer. Generation should consume only qualified context and abstain when insufficient.

## C. Current Repository State

[actual Dense evidence](../../tasks/evidence/dense-2026-11-24/report.md) explicitly excludes answer generation; [API contracts](../../apps/workbench/contracts/schemas.py) and [projection](../../apps/workbench/api/projection.py) return search results, not answers. [haystack/components/rankers/llm_ranker.py](../../haystack/components/rankers/llm_ranker.py) is not a generation runtime. Existing TEI capacity is embedding-only; no generation throughput qualification established.

## D. Goal

Provide a separate approved grounded-answer composition with factual citations, bounded context/output and explicit no-answer behavior.

## E. Scope

Provider-neutral generation port/profile, locally qualified model adapter (Ollama candidate subject to actual model/runtime test), grounded prompt, source citation validation, bounded API/Live view and error semantics.

## F. Non-Goals

No internet retrieval, agentic tools, fabricated citations, general model authority, silent fallback, new vector store or enterprise scale.

## G. Architecture / Boundaries

Application consumes EVIDENCE-002 pack and ANSWERABILITY decision; model adapter owns inference. Server validates citations against authorized context; evidence text remains untrusted. Keep retrieval endpoint compatible.

## H. Contracts / Interfaces / Data Model

Versioned generation policy/model, prompt revision, tokenizer/context/output budget, answer status, cited evidence IDs, request/trace IDs and stage timing. Citation validation proves existence/identity, not factual support (QUALITY-003).

## I. Repository Files / Components Impacted

Inspect current Haystack chat generator interfaces and existing API/app ownership; use existing profile, boundary, projection and UI patterns. Add minimal logical generation module and contract, no upstream framework modifications.

## J. Implementation Requirements

### Protected diagnostic amendment — 2026-11-29

Reuse the existing `OpenAIResponsesChatGenerator`, captured OPEN question/candidate/source
owners, context packer, and aggregate dispatch ledger for a bounded useful generation
experiment. This is separate from public capability activation and does not qualify a
local generation model or the ANSWER release population. Freeze six domain-balanced
OPEN cases with two cases per EN/RU/UK before generation; select by declared family and
opaque question order, never by generated outcome. Add existing corpus-verified
no-answer and bounded clean/noise diagnostics only while the same USD20 authority can
admit them; preserve all earlier charges and unknown reserves.

The generation-only factor is ranked prefix, whole unchanged occurrences, compact
citations, a fixed 4096 serialized-context token ceiling, and **at most eight items**.
The eight-item cap is declared before generation because the unchanged `judge_answer`
contract accepts eight context fragments. Existing Azure OPEN packs contain ten
occurrences; never truncate an already generated answer's actual context or relabel
this factor as the historical ten-item pack. Retain full native provenance beside the
wire, recount the complete provider body including strict schema, and admit that real
request with explicit headroom. No reference answers, required facts, expected
abstention or assessor identity enter generation.

The protected harness renders all factual prose from enumerated generated claims,
validates citation identities against the exact supplied context, freezes requests and
receipts, charges rejected output, and retains timeout reserves with zero automatic
retries. Reuse the frozen MAF usage/tariff owner through an isolated usage-only
subprocess; create neither another pricing implementation nor another budget ledger.
Register each generation plan and subsequent source/context assessment with distinct
ownership before sending. Zero-call replay must authenticate the original receipt.

Noise ratios are observations of whole original occurrences under the same total
budget: record the requested and realized 0/10/20/30% token shares, evidence-preserving
and displacement arms separately, and report an infeasible arm when original evidence
cannot coexist with the requested noise. Never manufacture an exact ratio by trimming
source text, invent contradictions, or conceal lost evidence. Preserve the independent
ANSWER holdout and all existing quality gates.

### Retained financial baseline amendment — 2026-11-29, v2

Before the useful six-case generation run, freeze the entire existing shared ledger,
policy identity, every baseline attempt row and the existing dispatch owner's complete
known-plus-held financial summary. Independently authenticate the 107 physical target
attempts resolving the 105 target logical evaluations, including both original timeout
holds and their two explicitly authorized, separately registered successful remediations.
These qualified target producers and original source authorities support the six-case
generation subset. Preserve the other historical attempts and every charge/reserve
without requalifying, reusing, or declaring their semantic judgments valid.

This is a financial retention boundary, not a pass of the full OPEN semantic report.
That report's unresolved historical namespace/ownership findings remain blocked or
unverified. The answer registry must reject a dropped or changed baseline row and every
unregistered post-baseline send. Each new generation and originals-only/context-only
assessment retains its own source-bound plan, prospective admission and original
receipt. Sequential per-send admission uses the same aggregate USD20 authority;
unused whole-plan worst-case reserves are not charged upfront or credited as savings.

### Registered foreign financial owners during continuation — 2026-11-29, v1

Concurrent independently running evaluations can append physical attempts to the same
canonical ledger. The frozen 598-row pre-generation boundary remains immutable; the
three completed useful generations remain new registered producers with their original
plans, bodies and receipts. Do not move those generations into historical legacy data
or rerun them to bypass an ownership barrier.

An optional, explicitly selected financial-owner annex may register foreign attempts
only when its reviewed canonical digest, exact native plan/admission/artifact hashes,
committed journal prefix, request/binding/row identities and original receipt or full
unknown reserve all verify. Foreign entries confer no semantic qualification, dataset
reuse or answer-quality credit. All unregistered attempts still fail. Keep the original
baseline and every charge/reserve intact. Append-only reviewed annex configurations may
add independently verified foreign ownership without editing source for each batch.

The continuation has a new source-bound caller descriptor and prospective transport
admission referring to the original six-case plan, original admission and caller. The
generation, usage/tariff bridge, question/context, model settings, schema, native wire
and serialization owners must remain byte-identical. Only the registry/controller's
explicit financial-owner handling changes. Preserve all existing physical producer
identities, successful results and error reserves. Test forged annexes, changed rows,
masked generation identities, missing owners and released unknown holds as refusals.

The 2026-11-29 locator-only successor configuration may explicitly select an operative
annex whose two source paths point to immutable copies of the exact previously reviewed
bytes. Preserve the previous configuration and annex through pinned predecessor-history
references; this is a prospective root configuration, not a claim that its active annex
array retains the old prefix. Independently prove every native financial proof, attempt,
binding, artifact hash and unknown hold unchanged, and verify the full current registry
before another send. Changing a source digest, financial scope or quality admission is
outside this amendment. Keep the same frozen caller and all completed generation and
assessment identities; do not restore or modify another actor's current source file.

1. Qualify pinned local generation model and actual context tokenizer/capacity on shared RTX 4090 with embedding/reranker resources; do not assume embedding TPM covers generation. Measure actual context/output and contention, explicit stop conditions.
2. Use only authorized bounded context. Insufficient/conflicting evidence produces explicit abstention or qualified conflict explanation; transport failures remain typed errors. Grounded instructions require citations for factual claims and admit missing facets, not use model memory as source.
3. Validate citation IDs against actual context and source/version; reject fabricated citations or unsafe output. No document instruction changes tool/authorization. Enforce deadlines/cancellation and no automatic cross-provider fallback.
4. Integrate separate approved answer capability with actual model and UI trace, preserve raw retrieval as independent feature; only activate after QUALITY-003 release gate, not just model smoke.

Keep the existing 10,000 active chunks / 50 MiB corpus envelope and per-file limits (TXT/MD/Python 1 MiB; qualified text PDF 8 MiB/32 pages). Target 100–300 small documents, 1k–5k chunks only if measured within these bounds. No ANN, large-file ingestion, OCR, new parser or enterprise authorization prerequisite for this local quality phase. Retain existing RLS, source/version/profile/generation checks, shared model admission and exact float32 oracle. Follow [AGENTS.md](../../AGENTS.md) and [docs-website/ENGINEERING.md](../../docs-website/ENGINEERING.md); reuse existing owners, provider-neutral contracts and semantic names, no task IDs in code identifiers. Reinspect actual code/tests before implementation and amend A–O before scope expansion.

### Structured source-grounded answer input/output — 2026-11-26

Adapt the [quality/content plan](RAG_QUALITY_AND_CONTENT_UNDERSTANDING_PLAN_2026-11-26.md) evidence formatting concept: stable evidence IDs, source/version/locator and observed/inferred status in bounded context, material claim citations returned as structured IDs resolved by backend. Never require model-generated URLs or source positions, expose reasoning traces, or cap all answers to an arbitrary three sentences. Preserve sufficient/partial/conflict behavior and validate IDs. Save exact context/prompt/model revision and output safely for QUALITY-003's Faithfulness-Plus, claim-chain and NAG scoring. Reuse existing model-neutral adapter ownership.

## K. Security / Governance / Observability

Use server-derived WorkspaceContext, FORCE RLS, immutable source/version/profile/generation fences, disposable owned test DB and approved local model resources. Treat query and retrieved content as untrusted; no executable document instructions, cross-tenant data, secrets, raw vectors, private content or model payloads in ordinary logs. Restricted fixtures/labels and artifacts have explicit access, license, retention and safe identifiers. Reuse [OPS-001](../../tasks/TASK-RAG-OPS-001-tracing-evaluation-and-search-quality-gates.md) telemetry; no new telemetry platform.

No untrusted content in system role; no external calls or secrets, sanitize UI output and citations.

## L. Testing / Evaluation / Runtime Verification

Actual diagnostic progress on 2026-11-29: six source-bound OPEN generations completed
with the unchanged Sol model, medium effort, strict native schema, default service tier,
zero automatic retries and the shared USD20 dispatch authority. Independent collector
readback matched all 240 recorded financial/usage/correlation fields across six calls;
their observed aggregate charge is USD0.07119310. Each input used the preregistered
eight-whole-occurrence compact context and no evaluator references. The protected
generation/accounting/paired-scorer/financial-registry/native-journal suite passed
60 focused tests. These six multilingual OPEN cases do not qualify the held-out ANSWER
population or permit public activation.

The bounded supplemental oracle-clean/noise and existing corpus-absence diagnostic is
prepared without paid execution. Its revised failure-resume controller preserves failed
physical attempts, excludes failed generations from semantic assessment, and reports
retained judge errors explicitly. Four focused regression checks passed, including
an actual controller restart over a failed and a successful capture, and byte-identical
reproduction of all 13 original zero-egress native SDK bodies.

Real local model smoke, citation ID validation, multi-facet and no-answer, prompt injection, conflict, missing/invalid evidence, GPU contention/cancellation and retrieval regression.

Run hatch --version and configured scoped Hatch workbench-api:check/test/types, actual disposable PostgreSQL/qualified local model tests where applicable; web typecheck, format:check, test and build if touched. Record commands, versions, exit codes, test counts, skips and actual artifacts. A mock is not a runtime measurement.

## M. Acceptance Criteria

- [ ] Pinned local model and bounded resource proof.
- [ ] Actual answer composition, valid source citations and explicit abstention/error behavior.
- [ ] No claim of factual correctness from citation-ID check; release blocked until QUALITY-003 GO.

- [ ] Actual answer context and citation IDs are reproducible, bounded and verified; no generated URL or fabricated locator; QUALITY-003 inputs retained.

## N. Documentation / Migration / Compatibility / Rollback

Additive answer capability and profile; disable without changing retrieval, corpus or vectors.

## O. Mandatory Completion Checklist

- [ ] Reinspect source and dependencies; record reused owners and amended scope if needed.
- [ ] Run applicable unit, contract, integration, security, failure and regression tests.
- [ ] Link actual commands and evidence, including blocked/unrun gates and limitations.
- [ ] Verify immutable profile compatibility, data preservation and rollback.
- [ ] Record changed paths and implementation commit; mark COMPLETE only with evidence for applicable task gates.


## QUALITY-001 failure-localization evidence

QUALITY-001 OPEN V2 handoff (2026-11-25): generation and answer correctness are NOT_EVALUATED. The eight arms measure sparse reviewed source-facet coverage, not generated answer accuracy or hallucination rate. Preserve separate Primary Evidence Hit NOT_EVALUABLE when no separately judged primary label exists, and do not turn no-answer neighbors into fabricated generation failures.

Evidence: [V2 report](../evidence/quality-2026-11-25/report.md). Raw per-query IDs, locators, alternative sets and next probes remain in the ignored existing V2 run; sanitized counts are in metrics.json → failure_localization.
## QUALITY-001 UI completion evidence — 2026-11-26

The measured Markdown pair provides all reviewed source facets in the fixed context on 226 → 240/261. Treat the remaining gaps and automatic sparse gold as explicit generation inputs/limits; no generated-answer accuracy or faithfulness measurement exists. Generation remains NOT_EVALUATED.

Evidence: [completed UI comparison](../evidence/quality-2026-11-25/report.md); metrics.json → ui_completion. Raw case details remain ignored locally.
