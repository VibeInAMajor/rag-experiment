# Semantic Judge

`semantic-judge` is a standalone MAF agent for evaluating supplied evidence. Select the `semantic-review` profile and one of four modes. Each invocation starts fresh and returns its prompt and output schema revisions. The caller supplies authorized text and owns reference approval, corpus coverage, and downstream scoring. [Runtime transport and limits](README.md)

The runtime also registers effort-specific Sol profiles for `low`, `medium`, `high`, `xhigh` and `max`, as described in the runtime README. Model support does not qualify a judge setting: the existing Medium calibration remains pinned, and other efforts do not inherit its evidence. Under the current operator decision, Workbench activation is based on configured capabilities and ordinary admission, not paid qualification.

Runtime 0.4.0 completes the separate cache/accounting engineering contract. The four semantic modes, their prompt/schema revisions and exact evidence validators stay unchanged. Default CLI results retain version 1; opt-in version 2 supplies typed cache, redacted wire-component, quota and accounting metadata. Scoped reference caching requires an explicit authorized scope and 30-minute data-reuse permission, with exact reconstruction of the user JSON. [Cache controls and compatibility](README.md#explicit-scoped-cache-controls)

Runtime 0.4.1 raises the configured provider/application deadline from 45 to 90 seconds for both Sol models and every reasoning profile. The SDK and application use the same profile deadline; callers must allow additional process startup/teardown time. Prompts, schemas, validators, token/byte caps, pricing and zero retries are unchanged. Historical timeout outcomes retain their original identity. [Deadline amendment](../../tasks/maf/TASK-MAF-002-semantic-judge-agent.md#deadline-amendment--operator-decision-2026-11-28)

Runtime 0.4.2 raises the CLI envelope to 32 KiB and the conservative full-input allowance to 32,768 units, with a USD 0.442112 reserve and USD 0.45 default per-call budget. The caller's source-token budget is separate. `judge_evidence/5` aligns supporting context with the existing necessary-or-materially-useful rubric and distinguishes missing answer coverage from violated scope. All schemas and deterministic validators are unchanged; real scope incompatibility still blocks direct evidence. Derivation, context and answer prompt revisions remain unchanged. [Measured intake amendment](../../tasks/maf/TASK-MAF-002-semantic-judge-agent.md#intake-and-evidence-prompt-amendment--operator-decision-2026-11-29)

Runtime 0.4.3 changes cache eligibility only: `explicit-30m/v3` includes the fixed native Structured Outputs schema in its offline reusable-prefix estimate. It preserves every semantic prompt/schema, scope/quote validator, inference setting and limit above. A new caller binding is required; a historical v2 verdict is not relabeled as a new v3 result. Real cache reuse remains a provider observation on useful DATASET-002 work. [Schema-aware cache controls](README.md#data-handling)

Runtime 0.4.4 raises exact quotations and source excerpts to 32,768 Unicode characters and exposes quotation/summary bounds in all four provider output schemas (`derive_reference/3`, `judge_evidence/2`, `judge_context/2`, `judge_answer/2`). The 256-KiB CLI and 1-MiB response envelopes accommodate ordinary source text; larger documents use caller-owned progressive windows and checkpoints. Local source/offset/hash/scope checks, semantic prompts, 90-second deadlines and zero retries remain. Historical schemas and outcomes retain their original identities. [Progressive intake amendment](../../tasks/maf/TASK-MAF-002-semantic-judge-agent.md#progressive-document-intake-and-quote-bounds--operator-decision-2026-11-29)

Runtime 0.4.5 replaces the provider-incompatible 0.4.4 regex lookaround with standard JSON Schema `minLength`/`maxLength`. Output revisions are `derive_reference/4`, `judge_evidence/3`, `judge_context/3` and `judge_answer/3`; all exact input/output schema hashes change. The 32,768-character bounds, local evidence validators, semantic prompts, cache v3, deadlines, pricing and reserve are preserved. Actual useful DATASET-002 requests establish provider acceptance of the new schema; they do not erase either historical 0.4.4 provider failure or qualify the entire dataset. A 90-second timeout remains an explicit operational error with unknown usage, rather than a semantic verdict.

## Invoke the judge

Save this authored example as `judge-request.json` in `apps/maf`.

```json
{
  "schema_version": 1,
  "request_id": "valve-reference",
  "agent_id": "semantic-judge",
  "profile_id": "semantic-review",
  "input": {
    "mode": "derive_reference",
    "question": "At what pressure does the valve open?",
    "language": "en",
    "scope": {"description": "The valve specification excerpt", "complete": false},
    "sources": [
      {
        "id": "valve-spec",
        "start": 0,
        "end": 25,
        "sha256": "f17dd8f5a18a185538f243ccb751afaee5e057112540ea019f477d6ac7375174",
        "text": "The valve opens at 3 bar."
      }
    ]
  }
}
```

```sh
hatch run run --allow-external --data-classification synthetic < judge-request.json
```

```powershell
Get-Content -Raw -Encoding UTF8 judge-request.json | hatch run run --allow-external --data-classification synthetic
```

A successful response has `outcome: "ok"` and a typed `output` containing `mode`, `answerability`, the scoped reference answer, separate facts, and exact evidence. For this example the reference should identify **3 bar** as a required fact. Each object uses a strict schema and rejects extra fields. Set `language` to `en`, `ru`, or `uk`. Quotes preserve the source's original language and characters. For a credential-free transport check, omit the opt-in flags. The sample returns `EGRESS_DISABLED` and records zero provider requests. [Contract DTOs](src/agent_runtime/agents/semantic_judge/contracts.py)

## Modes

| `input.mode` | Mode-specific input | Evaluation output |
| --- | --- | --- |
| `derive_reference` | `scope` with `description` and `complete`, plus original `sources` | `answerability`, nullable `reference_answer`, constraints, individually quoted required and optional facts, and `coverage_gaps` |
| `judge_evidence` | Frozen `reference`, one `candidate` and optional original context in `sources` | `category`, `grade`, `contradiction`, candidate spans, constraint and fact assessments |
| `judge_context` | Frozen `reference` and selected `context` | `sufficiency`, useful, irrelevant, redundant and contradictory spans, constraint and fact assessments |
| `judge_answer` | Frozen `reference`, actual `answer`, selected `context`, original `sources`, and `citations` | Claim and citation assessments, correctness, completeness, relevance, abstention, constraint and fact assessments |

All modes take a question and language. Set `scope.complete` only if the caller can establish completeness of the declared eligible scope. Derivation accepts original sources and question constraints inferred from the question. The caller can compare the resulting reference with prior labels after the invocation.

Current runtime 0.4.5 accepts up to 12 excerpts in `judge_context.context` and up to eight in each other source/context list. One excerpt accepts 32,768 Unicode code points. Send the complete selected context in its original order with exact text, offsets and hashes; MAF preserves all supplied excerpts. Both Sol profiles use the 256-KiB invocation envelope, 196,608 conservative full-input units and 32,000 generated tokens. Larger original files use caller-owned progressive windows with complete original-range coverage and resumable checkpoints; a per-invocation bound must not silently discard the rest of a file. Historical 0.3.3/0.4.2 limits and the v8 pilot retain their original identities. [Runtime limits and progressive execution](README.md#execution-limits-and-estimated-spend) · [DATASET-002 pilot scope](../../tasks/quality/TASK-RAG-DATASET-002-source-grounded-ranking-judgments.md)

`derive_reference` returns a concise `reference_answer` of at most 600 characters. The provider schema and local validator enforce the same bound. The ordered facts retain the supporting quotations and procedural detail.

Review and freeze the reference before the three downstream modes. Supply `reference` with an opaque `revision`, the derived `answerability`, `constraints` containing `id` and `description`, and `facts` containing `id`, `statement`, and `required`. Keep the original quotations from the derivation in the caller's reference record. Downstream evidence and citations resolve against the excerpts supplied for that invocation. Provide an empty list for an allowed empty `sources` or `citations` field. Answer citations use `id` and the corresponding `source_id`.

Answer completeness measures coverage of required facts by supported claims. When an answer solely declines to provide the requested answer, use `not_applicable` for factual correctness and completeness, an empty `claims` list, and a separate abstention verdict. A citation is assessed against the particular excerpt it points to. Exact quotations can demonstrate either support or contradiction.

### Evidence rubric

| Category | Grade | Evidence requirement |
| --- | ---: | --- |
| `direct` | 3 | Candidate text establishes at least one complete required fact within the requested scope. |
| `partial` | 1 | Candidate text gives concrete, incomplete support for a required fact. |
| `supporting` | 1 | Candidate text contributes materially useful context for a required fact. The rationale identifies the contribution. |
| `topically_related` | 0 | The candidate discusses the same product, service, entity or subject but supplies no answer support. |
| `irrelevant` | 0 | The candidate discusses a different subject with no meaningful overlap. |
| `wrong_scope` | 0 | Candidate pertains to a different entity, event, time, edition, unit or other question constraint. |
| `contradictory` | 0 | Candidate directly conflicts with a scoped reference fact. |
| `unknown` | `null` | The available evidence leaves the assessment ambiguous. |

Passage grade measures the passage's contribution. Context sufficiency measures coverage of all required facts and applicable constraints across the selected pack. A directly supported fact can coexist with other missing facts, irrelevant spans, or conflicting evidence.

Attribute a quoted value to the entity, event or record asked about before awarding credit. When the text leaves that attribution unresolved and establishes no separate required fact, the judge returns `unknown` with a null grade.

### Quote and scope validation

Every excerpt contains `id`, `start`, `end`, `sha256`, and `text`. IDs are opaque and unique across the supplied excerpts. Ranges are half-open Unicode code-point offsets in the source. Hash the UTF-8 bytes of the exact excerpt text, preserving whitespace. Every quote includes `source_id`, `text`, `start`, and `end`. The validator checks supplied numeric offsets against the text. When both quote offsets are null, the validator can resolve a unique exact match to its source coordinates. A repeated quote requires explicit matching offsets or a longer exact quote that is unique. Positive candidate grades require a quote from the candidate linked to a required fact. [Evidence validators](src/agent_runtime/agents/semantic_judge/validation.py)

`not_found_in_complete_eligible_scope` requires complete declared scope. `not_found_in_supplied_excerpt` records absence within an incomplete excerpt set. `partially_answerable` retains supported facts and records missing coverage. An unresolved semantic `unknown` verdict is a valid typed result. Provider refusal, invalid quote or ID, malformed output, and timeout use the runtime error envelope.

### Semantic states and qualification boundaries

Follow the repository-wide [contract consistency and review-before-change rules](../../docs-website/ENGINEERING.md#contract-consistency-and-review-before-change) before modifying the judge. The following describes qualified semantics and requirements for future evaluation work; it does not introduce a new executable contract or change the frozen v6 qualification.

A pure abstention from asserting the requested answer uses `correctness: not_applicable`, `completeness: not_applicable`, `claims: []`, and a separately assessed `abstention` verdict. This is not an operational failure and does not require fictitious material facts. Statements about what supplied excerpts cover must stay within that evidence scope; do not claim unverified corpus-wide absence. Do not hide substantive factual claims as pure abstention. Mixed answers containing substantive claims require assessment of those claims. Continue to assess supplied constraints and facts. Where mixed or cited abstention is not unambiguously represented by the current contract, define and qualify an explicit representation before extending it.

A `complete` factual verdict requires declared required facts, supported fact assessments and grounded claims covering them; a `correct` factual verdict requires grounded material claims. Do not weaken either invariant to admit pure abstention. `unknown`, `not_applicable`, and runtime `INVALID_OUTPUT` are distinct; do not map them to factual success or grade zero by default. The current prompt and regression test establish the pure-abstention representation, not exhaustive deterministic enforcement of every cross-field combination. Add positive and negative cross-field controls before qualifying new answer-evaluation behavior.

Distinguish `topically_related` (same subject without answer support) from `irrelevant` (different subject without meaningful overlap) consistently across languages. Maintain exact category repeatability under the current frozen qualification protocol. A future semantic-decision consistency metric may supplement, but must not silently replace, that gate. Define any equivalence policy before a new run and preserve material distinctions such as `wrong_scope` and `contradictory`.

When qualifying citation-support behavior for future answer-quality evaluation, explicitly check the expected status of each citation; quote, ID and offset validity alone cannot establish semantic support. The current calibration does not assert every expected citation status independently. Under [QUALITY-003](../../tasks/quality/TASK-RAG-QUALITY-003-grounded-answer-correctness-evaluation.md), distinguish original-source correctness, support in the exact generator-visible context, and context-to-original fidelity (Faithfulness-Plus). The current answer validator resolves evidence against supplied context and original sources together; that is not proof of separate faithfulness. A source the generator never received cannot establish generator-context support. Missing generator inputs or unverified coverage remain unresolved or not evaluated, as appropriate. The caller owns source coverage, generator-context capture, independent reference approval and deterministic final scoring.

### Context sufficiency and diagnostic answerability

Context sufficiency is not corpus answerability. A raw `insufficient` verdict means that the selected context lacks useful support for the requested answer; it cannot determine whether that answer exists elsewhere. The caller combines the raw result with separately verified original-corpus scope and reference answerability. For a verified no-answer reference and an admitted insufficient context, the diagnostic report should display `EXPECTED_NO_ANSWER` rather than a retrieval miss. Incomplete coverage, ambiguous evidence or an operational error must never be silently converted to expected absence. Keep the raw judge verdict and provenance unchanged. This projection belongs to [ANSWERABILITY-001 Phase A](../../tasks/quality/TASK-RAG-ANSWERABILITY-001-insufficient-evidence-and-abstention.md#two-phase-execution-and-diagnostic-classification--2026-11-28); it does not change the prompt, schema, or deterministic validator. Actual generator abstention remains unevaluated until the corresponding runtime evaluation.

## Calibration and versioning

Run the control preflight from `apps/maf`. It validates the manifest and the planned request bounds without provider calls.

```sh
hatch run calibrate --check
```

With the approved project key in the launching process's `OPENAI_API_KEY`, run the frozen qualification cases.

```sh
hatch run calibrate --allow-external --report calibration/live-report.jsonl
```

The runner submits authored cases and public original-source excerpts through `semantic-review`. It checks predeclared outcomes and repeats a subset across languages or opaque IDs. Use `--development` and a separate report path to run authored development probes. These commands are retained for optional targeted diagnostics and historical reproducibility, not prerequisites for selecting a configured Sol model or starting an audit. The current [MAF-002 decision](../../tasks/maf/TASK-MAF-002-semantic-judge-agent.md) requires functional checks and actual source-grounded DATASET-002 evaluation, not repeated paid model qualification. An inconclusive or disputed case remains unresolved for that dataset's caller. [Calibration task and verification](../../tasks/maf/TASK-MAF-002-semantic-judge-agent.md)

On a failure, the local calibration checkpoint can include a bounded `failure_stage` such as `transport`, `output_schema`, or `evidence_validation`. Verdict rejections also record a fixed `failure_reason` such as `complete_without_required_facts`, `quote_not_found`, or `quote_offsets_unpaired`. For schema failures, `failure_field` may identify a declared top-level field. The public JSON envelope carries the same error codes. The report omits rejected response text, unrecognized field names and exception messages.

Bump the corresponding mode revision when its prompt, output contract, or rubric changes. Preserve the exact prompt and input and output schema fingerprints together with the runtime and admission limits, model and profile, control manifest digest, per-case verdicts, and observed usage. Qualify changes with the same gates before adopting them. [Versioned prompts](src/agent_runtime/agents/semantic_judge/instructions.py)
