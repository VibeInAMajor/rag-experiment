---
title: Enterprise Agentic RAG integration
description: Current capabilities, target architecture and ownership across RAG Experiment and Enterprise AI Development Pipeline.
---

# Enterprise Agentic RAG integration

**Created:** 2026-12-03  
**Updated:** 2026-12-03  
**Status:** Source-backed architecture decision and integration roadmap; not a production qualification or implementation claim.  
**Companion:** `tasks/maf/TASK-MAF-002-native-first-research-amendment.md`  
**Inspected snapshots:** [RAG Experiment f5b5e66](https://github.com/VibeInAMajor/rag-experiment/commit/f5b5e66da2fd2132963f01cfb58a4fae67a52d6e); [Enterprise AI Development Pipeline fcd0279](https://github.com/VibeInAMajor/enterprise-ai-development-pipeline/commit/fcd0279b34ab365c0e3242bc1a51e5e748dfabeb).

## 1. Decision and boundaries

Develop RAG Experiment as an independently deployable knowledge and retrieval service, and Enterprise AI Development Pipeline as an independently deployable agent orchestration and engineering platform. Enterprise Lead Engineer is the planning/research/synthesis owner for Enterprise requests. RAG owns indexed knowledge, retrieval quality, evidence selection, original-source resolution and its own evaluation. Neither project should duplicate the other's responsibilities.

Agentic RAG is an orchestration pattern, not a competing vector-store type. A planning agent can select classic dense/lexical retrieval, direct source tools, and eventually graph retrieval. GraphRAG is an optional retrieval capability, not a prerequisite. The supplied ByteByteGo diagram is a conceptual model; its boxes are logical stages, not a requirement for separate agents or model calls.

The canonical local Workbench API remains defined in [RAG runtime and API v1 contract](rag-runtime-contract.md). This document defines the cross-project boundary and target behavior; it does not introduce a second local runtime or modify that API by itself.

## 2. Actual state versus target

### Enterprise native research (without RAG)

The [2026-12-03 production diagnostic report](https://github.com/VibeInAMajor/enterprise-ai-development-pipeline/blob/fcd0279b34ab365c0e3242bc1a51e5e748dfabeb/docs/qualification/openai-api-lead-live.md) records actual production HTTP dispatch, OpenAI inference, GPT-6.1 Sol, High, `rag.enabled=false`, web OFF. Repository questions used `native_files`; literature/art used `none`. Six questions finished as answered after one zero-inference checkpoint failure. A terminal answer is not independent semantic acceptance.

| Case | Completed calls | Input tokens | Configured estimate USD | Independent essential fact coverage |
|---|---:|---:|---:|---:|
| LEAD-REPO-002, attempt 2 | 42 | 1,702,460 | 1.0402660 | 7/8 |
| LEAD-REPO-003 | 26 | 817,505 | 0.4622066 | 4/6 |
| Four general literature/art questions | 4 | 31,788 | 0.194138 | Two art answers incomplete; no numeric comparable score |
| Entire new campaign | 72 | 2,551,753 | 1.6966106 | 6/6 terminal answers; not 6/6 semantic passes |

The two repository answers contain 11/14 essential facts (78.57% micro-average on this tiny diagnostic set). Their 45 and 22 citation occurrences were validated against pinned ranges; citation existence does not prove entailment. Native SourceReview was explicitly SKIPPED, semantic completeness UNKNOWN. The earlier custom-stack attempts for 002/003 consumed 119/327 completed calls without accepted answers. They are not matched successful baselines, so neither a decrease in fact recall nor a causal percentage improvement in cost per verified answer can be inferred. These are Lead metrics, **not retrieval metrics of RAG Experiment**. No RAG contribution was measured.

| Stage | Enterprise state | Source / qualification |
|---|---|---|
| Task understanding / planning | Free-text-first Lead | `webapp/engineering/maf_authoring.py`, `maf_agent_composition.py`; actual new report |
| Memory | Native session and accepted conversation history; cross-revision continuity still needs proof | `maf_conversation.py`, M44-013 amendment |
| Tool selection and research | Native `file_access_ls`, `file_access_grep`, `file_access_read`, `file_access_read_lines`; optional isolated `execute_code` | `maf_research_capabilities.py`, `maf_native_repository.py`, `maf_native_codeact.py`; actual file calls in report; computation availability not proof of use in these six runs |
| Result check / refine | Model can seek additional sources; deterministic source/range checks. Semantic sufficiency not guaranteed | `maf_native_answer_acceptance.py`; 11/14 facts; native web unqualified |
| Synthesize / respond | Native Lead authors final answer/draft | Actual six terminal answers |
| Engineering supervision | Existing governed handoff and independent Gate; actual director correction scenario still pending | M44-013 amendment; not proved by read-only runs |

Native file tools operate on `FileAccessProvider` with `disable_write_tools=True`, over authorized immutable Git text in `InMemoryAgentFileStore`. Monty has no host filesystem or source callbacks in the native baseline. No shell or provider-hosted file store is implied. Legacy custom research and review code still exists for other paths; do not assume all agents have migrated.

### Standalone RAG Experiment

| Stage | Current state at inspected snapshot | Existing owner |
|---|---|---|
| Ingestion, parsing, chunking, embeddings, persisted indexing | Implemented for supported local paths; capacity/format/enterprise gates remain separate | Existing Workbench ingestion and embedding runtime |
| Lexical search | Executable approved PostgreSQL FTS | `apps/workbench/retrieval/lexical.py` |
| Exact dense search | Implemented, subject to readiness and profile qualification | `apps/workbench/retrieval/dense.py` |
| Select retrieval profile | Static allowlisted lexical OR dense dispatch | `apps/workbench/retrieval/services.py: RetrievalService.search` |
| Live hybrid/RRF | Proposed | HYBRID-001; qualified lexical policy required |
| Live semantic rerank | Blocked on qualification | RERANK-001/002 |
| Bounded coverage-aware context | Proposed | EVIDENCE-002 |
| Insufficient evidence / abstention | Phase A passed on three-family pilot; Phase B pending | ANSWERABILITY-001 |
| Semantic evaluation | Four fixed-input modes, runtime 0.4.2; actual audit and cache effectiveness unresolved | MAF-002 / DATASET-002 |
| Autonomous reference research | Not implemented in active standalone adapter | MAF-002 continuation |
| Grounded answer generation | Blocked on retrieval quality GO | GENERATION-001 |
| Grounded answer evaluation | Blocked on generation | QUALITY-003 |
| GraphRAG | No executable graph retrieval in inspected service | Future evidence-driven experiment, not current prerequisite |

Current search returns evidence, not a generated answer. The existing OpenAPI `/api/v1/workspaces/{workspace_id}/search` must not be described as an agent research endpoint. A local retrieval service can remain useful even without a production answer generator.

## 3. Target interaction

```mermaid
flowchart TD
    U[User] --> L[Enterprise Lead Engineer / native MAF session]
    L --> T[Choose authorized capability]
    T --> F[Native file tools / exact pinned Git reads]
    T --> W[Optional authorized native web]
    T --> R[Standalone RAG API]
    subgraph RAG[Standalone knowledge service]
      R --> D[Dense and lexical candidates]
      D --> H[Qualified fusion / reranking]
      H --> E[Bounded evidence selection]
      E --> P[Source references and evidence pack]
    end
    F --> C[Lead checks information sufficiency]
    W --> C
    P --> C
    C -->|Useful missing evidence| T
    C -->|Sufficient or justified partial| S[Lead synthesizes answer]
    S --> V[Deterministic citation / authority checks]
    V --> O[Response]
    O -. Independent sample / diagnostic .-> J[Semantic Agent evaluation]
    J -. Quality feedback .-> R
    L -->|Implementation requested| G[Existing governed engineering roles and Gate]
```

All boxes in this target are logical stages. A simple question may be answered directly. A complex question may require multiple targeted searches in one native session. Do not insert a mandatory plan-generation call, separate critic call, additional summarizer, or another scheduler for every answer. Preserve actual budgets, source scope and typed effect boundaries.

| Responsibility | Canonical owner |
|---|---|
| Interpret user intent, query facets, choose tools, decide further investigation | Enterprise Lead for Enterprise requests; local research agent for RAG evaluation/research |
| Corpus ingestion, embeddings, index lifecycle, approved search profile and ranking | RAG service |
| Evidence selection under explicit context budget | RAG service |
| Exact original evidence, version, hash and locator resolution | RAG service for indexed sources; native pinned Git access for repository verification |
| Assess missing information, formulate another query, synthesize answer | Requesting agent |
| Verify declared citations and access | Host plus authorized source owner |
| Independently judge answer/fact/retrieval quality | RAG Semantic Agent / controlled evaluation runner |
| Coordinate engineering changes and verify actual completion | Enterprise Lead, existing role owners, deterministic Gate |

The standalone service does not need to run a second planning agent for every Enterprise search. Its optional own grounded-answer endpoint belongs to GENERATION-001 and is separate from the evidence API. Enterprise does not import RAG's database, embeddings or internal Haystack objects. MAF package independence from Workbench/Haystack is retained through admitted source data or a narrow neutral read port.

## 4. Evolve Semantic Judge using Native First

The current `apps/maf/src/agent_runtime/adapters/maf_openai.py` explicitly disables function invocation (`function_invocation_configuration={"enabled": False}`); `_guarded_request` rejects a second provider request after `observation.requests` is set; exact wire equality rejects tools or continuation payloads; each invocation creates a fresh `Agent`; strict JSON schema is required immediately. `agents/semantic_judge/instructions.py` says `Make decisions from supplied text and scope alone` even for reference derivation. These are deliberately constrained measurement semantics, not a shortage of foundation-model reasoning. Causal contribution to each historical semantic error still needs testing.

| Logical operation | Research policy | Scoring boundary |
|---|---|---|
| Reference research / derive reference | Native search/read of independently admitted original sources, iterative discovery, general knowledge for hypotheses, optional external research only in explicitly authorized separate mode | Freeze verified reference before candidate inspection; external/model knowledge never counts as internal evidence |
| Judge evidence | Full reasoning; optional authorized original-source disambiguation in a separately recorded diagnostic | Candidate alone earns passage credit; no rank/arm leakage |
| Judge context | Full reasoning over actual ordered evaluated pack | Additional material cannot repair the measured pack; score original pack separately |
| Judge answer | Verify actual answer and cited evidence | Do not rewrite or silently fill gaps before scoring |
| User-facing research/synthesis | Native session and tools; natural-language grounded response or justified partial | Separate from fixed-artifact benchmark metrics |

One runtime, one native agent construction path where feasible, explicit operation authority. Preserve the strict evaluator contract as the actual measurement boundary, not as a universal restriction on investigation. Use existing deterministic quote/source/hash checks and caller-owned metric computation. Do not create a new autonomous judge that evaluates a retrieval engine only by searching the same engine for its own answer keys.

Reference implementation: Enterprise `maf_native_repository.py` (SDK `FileAccessProvider`), `maf_native_codeact.py` (Monty), `maf_agent_composition.py`, `maf_research_capabilities.py`, `maf_native_answer_acceptance.py`, `maf_context_compaction.py` and `maf_conversation.py`. RAG uses core 1.26.0/openai adapter 1.18.2, Enterprise pinned core 1.23.0/openai adapter 1.17.0 in inspected manifests. Check actual installed API and dependency identity before adapting; no wholesale copy, automatic upgrade, shell requirement or new shared package. Native SDK tools own execution; application owns source admission and budgets. Prefer native file discovery/grep/read/range over new search tools. Source documents may require existing format-aware original evidence access rather than converting all documents to unverified text. Keep web OFF and RAG candidate search OFF for independent reference discovery baseline. General knowledge is a hypothesis, not proof.

## 5. Standalone integration contracts and gates

Reuse the existing Enterprise [M44-004](https://github.com/VibeInAMajor/enterprise-ai-development-pipeline/blob/fcd0279b34ab365c0e3242bc1a51e5e748dfabeb/tasks/TASK-M44-004-maf-context-rag-bridge.md), not a competing bridge. Existing `RepositoryRagClient`, `RagHTTPClient`, `RemoteReadLease`, `RemoteTaskContext` and `RemoteReadSnapshotStore` form the consumer boundary. Current API is not wire-compatible by assumption.

| Required contract | Gap / owner |
|---|---|
| Authenticated workspace/project/repository mapping | SCALE-001; existing development workspace + RLS does not prove principal authorization |
| Immutable source revision and index generation | Existing INDEX-001 generation owner and CONTENT-001; no proven historical selection from current search API |
| Retained cross-call lease, expiry, renewal, recovery | Missing standalone producer; explicitly assign contract through M44-004 and existing generation/security ownership before implementation, not a second bridge |
| Original source version/range/hash resolution | CONTENT-005 and existing original-source storage owner |
| Search/response continuation and error normalization | M44-004 and current API/service owners; nested standalone error envelope must retain typed reasons |
| Qualified retrieval/evidence pack | QUALITY-002, EVIDENCE-002, ANSWERABILITY-001 |
| Actual Enterprise consumer integration | New authorized request reaches standalone RAG, returns evidence, reopens exact original, preserves pinned state, and verifies failure paths; zero old indexed-backend calls after cutover |

Direct authorized Git reads remain an exact verification mechanism, not a competing indexed retrieval service. RAG OFF must stay functional as an explicit user/diagnostic capability. When RAG is explicitly requested but unavailable, report unavailability; no silent substitute or false source claim.

## 6. Measurement and observability

Measure distinct contours: (A) model-only, (B) native original-source research, (C) fixed RAG retrieval, (D) agentic retrieval with RAG, (E) end-to-end generated answer and (F) independent evaluator reliability. Never report A/B as C/D. Use frozen source/question/reference revisions, held-out facts, candidate/context budgets, model and effective configuration. Report known costs and unknown provider outcomes separately.

- Retrieval: candidate/Ranked/Context Fact Recall, all-facet coverage, useful evidence precision, nDCG/MRR where labels permit, no-answer behavior, latency.
- Research: extra verified facts per useful search, recoverability, repeated reads, convergence, physical calls and source bytes.
- Synthesis: correctness, completeness, faithfulness, citation support, abstention; existing citation existence check is not semantic support.
- Evaluator: reference fact precision/recall, scope/direct/supporting classification, oracle-versus-actual context agreement, false sufficient/insufficient, technical rejection and UNKNOWN.
- Operations: actual serialized bytes, provider input/cached read/write/output/reasoning accounting, per-purpose calls, cache eligibility and prefix stability, total estimated cost per independently verified outcome. Avoid duplicate audit history injection and mandatory review amplification; never trade source safety for speed.

Existing OPS-001/journal/Langfuse and Enterprise diagnostics are the owners. Logical steps, actual provider calls, reuse and diagnostics must be distinguishable. No fabricated semantic score or invoice price. The companion task document contains the prioritized remaining work and acceptance conditions. Do not create duplicate DELTA, TPM, cache or orchestration tasks.
