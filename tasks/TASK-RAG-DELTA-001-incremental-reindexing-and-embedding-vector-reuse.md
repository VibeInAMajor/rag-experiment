# TASK-RAG-DELTA-001 — Version-aware chunk deltas and safe embedding reuse

**Created:** 2026-11-23  
**Updated:** 2026-12-03\
**Status:** COMPLETE — implementation and local delta publication qualified\
**Priority:** P1  
**Dependencies:** EMBED-002, INDEX-001, PROFILE-001; CONTENT-001 for evidence  
**Source reviewed:** cb7fe844084133b7e09a623e0e39767af1e0d9f1  
**Target:** tasks/TASK-RAG-DELTA-001-incremental-reindexing-and-embedding-vector-reuse.md

## A. Title

Version-aware chunk deltas and safe embedding reuse

## B. Context / Problem

The current publisher handles whole-source unchanged detection using source and processing fingerprint, while changing a small part of a document will otherwise require rebuilding embeddings. Reusing vectors by raw text hash alone is wrong when headings, task instructions, normalization or model/tokenizer revision differ. We need safe per-chunk matching linked to source version, profile and tenant.

## C. Current Repository State

[parsing.py](../apps/workbench/parsing/parsing.py) and [parser_registry.py](../apps/workbench/parsing/parser_registry.py) own verified file classification; [chunking.py](../apps/workbench/chunking/chunking.py), [ingestion.py](../apps/workbench/ingestion/ingestion.py) and [postgres_ingestion.py](../apps/workbench/postgres/postgres_ingestion.py) implement bounded parsing, jobs and PostgreSQL publication. [models.py](../apps/workbench/persistence/models.py) and [postgres.py](../apps/workbench/postgres/postgres.py) own workspace-scoped source versions and lexical/vector storage. [application.py](../apps/workbench/api/application.py), [schemas.py](../apps/workbench/contracts/schemas.py) own API/capabilities. [pdf_worker.py](../apps/workbench/parsing/pdf/pdf_worker.py), [pdf_models.py](../apps/workbench/parsing/pdf/pdf_models.py), [pdf_chunking_adapter.py](../apps/workbench/chunking/pdf/pdf_chunking_adapter.py) already implement substantial offline Docling text/table processing; do not duplicate them.
[postgres_ingestion.py](../apps/workbench/postgres/postgres_ingestion.py) returns unchanged on matching active content_hash and processing_profile_fingerprint. [chunking.py](../apps/workbench/chunking/chunking.py) prepares structured chunks; [ingestion.py](../apps/workbench/ingestion/ingestion.py) persists processing identity. Completed EMBED-002 supplies the durable exact-input vector cache; this task adds bounded structural diagnostics, scoped execution, physical validation and measured qualification over that owner.

**Verification:** source audit and actual recipient PostgreSQL/TEI/HTTP/browser evidence are linked in [the completion report](evidence/delta-2026-12-03/report.md). Fixture, parser, model and public API boundaries are recorded separately.

### Current reinspection and contract reconciliation — 2026-12-03

Baseline `c7b96d3`, branch `ui`, was clean. The original statement that no cross-version reuse registry exists is resolved: completed EMBED-002 already supplies migration `0005`'s immutable workspace/profile/processing/input-key vector cache, physically backed occurrence mappings, leases and complete semantic-generation gates. CONTENT-001 and the version-history UI are implemented through migration `0006`. This task extends the existing owners with an explicit pure source/chunk delta plan, scoped execution, measurements and qualification; it does not add a second cache or source store. Applied migrations remain untouched.

Publication wording is reconciled against the canonical EMBED-002/INDEX-001 contracts before implementation. Existing lexical publication activates the accepted source version immediately. A semantic generation qualifies only after complete current coverage; the previous immutable semantic generation and vectors remain retained, but cannot be served under the new active-version identity. Counterexample: serving a prior-version Dense result after lexical version B is accepted violates this task's zero-stale-active-version gate. Therefore "leave old active on failure" means preserve the previous valid semantic data and fail the new semantic readiness closed, not silently serve old citations or roll back an already accepted lexical upload. Model failure retains lexical availability with explicit Dense NOT_READY. No additional publication manifest, migration or authority boundary is introduced.

The donor commit and its source/license were read locally at the pinned revision. Its multiset occurrence matching, explicit physical-existence requirement and current-provenance rule are mapped to the existing PostgreSQL vector rows and new occurrence mappings. Qdrant point identities and donor source/test implementations are not copied. Independently authored recipient tests exercise the corresponding scenarios. Heading invalidation tests explicitly enable heading context; when heading context is disabled, unchanged exact model inputs may safely reuse vectors.

Source-event qualification respects the existing authority boundary: NEW/UNCHANGED/CHANGED/DELETED/RENAME/METADATA_ACL/PROFILE_CHANGE are explicit observations in the pure planner. This task adds no delete or ACL-write API. Active-retrieval cleanup is exercised through real superseding source publication and stale-job/result fences, while immutable source, original and vector history remains retained. An authorized absence classification is tested independently; it never grants destructive cleanup permission.

## D. Goal

A 100-chunk source edit reuses compatible unchanged vectors while new version remains fully attributable to correct source spans; model/profiles changes invalidate reuse deterministically. Partial failures never activate incomplete semantic generation.

## E. Scope

Stable per-chunk model input fingerprint, structural delta plan, duplicate-instance provenance, tenant-safe embedding reuse ledger, selective embedding jobs, qualification and savings metrics.

## F. Non-Goals

No global cross-workspace cache by default, no semantic VLM guess that texts are equal, no reused vectors after tokenizer/model/context mismatch, no removal of source history.

## G. Architecture / Boundaries

Versioned source/chunks -> existing paged embedding worker -> tenant/profile/exact-input physical cache lookup -> vector reuse or EmbeddingPort miss -> complete semantic generation through the existing PostgreSQL writer and index revision. An optional bounded DeltaPlanner and direct observed-predecessor reader classify structural changes for diagnostics and qualification alongside that execution path. The worker does not reconstruct/tokenize a whole old source merely to authorize an already exact cache key. This preserves EMBED-002's bounded pages and cold fallback when historical affixes are unavailable. Original EvidenceReference remains linked by version, not by text alone.

## H. Contracts / Interfaces / Data Model

ReuseKey{workspace_id,model_input_sha256 including heading+instruction,tokenizer_digest,model_digest,embedding_profile_revision,dimensions,normalization_revision}; DeltaPlan{new_source_version,old_source_version,unchanged,modified,added,removed,reused_vectors,new_vectors,skipped_reason}. Reused vector record must not overwrite original chunk source offsets or asset references.

External schema changes MUST be reviewed in Pydantic/OpenAPI/client and versioned explicitly.

## I. Repository Files / Components Impacted

CREATE apps/workbench/ingestion/delta_indexing.py, apps/workbench/ingestion/tests/test_delta_indexing.py, golden fixtures with code, MD and tables. MODIFY embedding ingestion backfill implementation minimally and reuse [postgres_ingestion.py](../apps/workbench/postgres/postgres_ingestion.py) and CONTENT-001 evidence links. No new source store.

MUST NOT modify applied 0001/0002, framework haystack/, unrelated Live profile score labels, Preview fixtures or authority of existing store.

### I.1. Source-level reuse matrix — refreshed 2026-11-23

**Recipient code anchors (real files, inspected):**

| Repository file | Existing owner; exact integration role |
| --- | --- |
| [`apps/workbench/ingestion/ingestion.py`](../apps/workbench/ingestion/ingestion.py) | full-source SHA and processing profile recorded on upload |
| [`apps/workbench/postgres/postgres_ingestion.py`](../apps/workbench/postgres/postgres_ingestion.py) | unchanged source/idempotent replay and complete source version switch |
| [`apps/workbench/chunking/chunking.py`](../apps/workbench/chunking/chunking.py) | PreparedChunk and structural identity+profile fingerprint |
| [`apps/workbench/chunking/chunking_adapters.py`](../apps/workbench/chunking/chunking_adapters.py) | source-provenance-compatible projection into prepared chunks |
| [`apps/workbench/persistence/models.py`](../apps/workbench/persistence/models.py) | Chunk/SourceVersion models and workspace ownership |
| [`apps/workbench/postgres/postgres.py`](../apps/workbench/postgres/postgres.py) | existing active source version and vector_search; no physical point alias |
| [`apps/workbench/api/tests/test_python_ingestion.py`](../apps/workbench/api/tests/test_python_ingestion.py) | code source-update and AST provenance fixture |
| [`apps/workbench/postgres/tests/test_ingestion_persistence.py`](../apps/workbench/postgres/tests/test_ingestion_persistence.py) | duplicate, conflict, failure and version checks |

**Pinned previous-project candidates (do NOT copy unlicensed code or Qdrant/SQLite infrastructure):** donor commit `955fd049949d3fc462d555be14774e4b255aa15c`.

| Pinned previous-project source | Targeted symbol/behavior |
| --- | --- |
| [`src/enterprise_ai_pipeline/rag/chunk_delta.py`](https://github.com/VibeInAMajor/enterprise-ai-development-pipeline/blob/955fd049949d3fc462d555be14774e4b255aa15c/src/enterprise_ai_pipeline/rag/chunk_delta.py) | plan_chunk_delta multiset matching preserving repeated occurrences, verified point presence |
| [`src/rag_reference/cache/document_delta_lookup.py`](https://github.com/VibeInAMajor/enterprise-ai-development-pipeline/blob/955fd049949d3fc462d555be14774e4b255aa15c/src/rag_reference/cache/document_delta_lookup.py) | DocumentDeltaLookup direct prior-version lookup avoiding global snapshot scan |
| [`src/rag_reference/indexing/chunk_delta_execution.py`](https://github.com/VibeInAMajor/enterprise-ai-development-pipeline/blob/955fd049949d3fc462d555be14774e4b255aa15c/src/rag_reference/indexing/chunk_delta_execution.py) | SourceDeltaContext/materialized_chunk_delta mapping |
| [`src/rag_reference/indexing/document_delta_plan.py`](https://github.com/VibeInAMajor/enterprise-ai-development-pipeline/blob/955fd049949d3fc462d555be14774e4b255aa15c/src/rag_reference/indexing/document_delta_plan.py) | DocumentDeltaPlan new/changed/deleted/renamed source cases |
| [`src/rag_reference/indexing/physical_delta.py`](https://github.com/VibeInAMajor/enterprise-ai-development-pipeline/blob/955fd049949d3fc462d555be14774e4b255aa15c/src/rag_reference/indexing/physical_delta.py) | plan_saved_corpus logic; conceptual only, no Qdrant pools |
| [`tests/pipeline/test_chunk_level_repository_delta.py`](https://github.com/VibeInAMajor/enterprise-ai-development-pipeline/blob/955fd049949d3fc462d555be14774e4b255aa15c/tests/pipeline/test_chunk_level_repository_delta.py) | chunk differential and duplicate occurrence test scenarios |
| [`tests/pipeline/test_document_delta_refresh.py`](https://github.com/VibeInAMajor/enterprise-ai-development-pipeline/blob/955fd049949d3fc462d555be14774e4b255aa15c/tests/pipeline/test_document_delta_refresh.py) | source rename/delete/change/restart scenarios |
| [`tests/pipeline/test_rag_chunk_delta_runtime.py`](https://github.com/VibeInAMajor/enterprise-ai-development-pipeline/blob/955fd049949d3fc462d555be14774e4b255aa15c/tests/pipeline/test_rag_chunk_delta_runtime.py) | test_duplicate_occurrence_add_remove_never_rewrites_inherited_vector and source replay |
| [`tests/pipeline/test_semantic_restore_delta_lifecycle.py`](https://github.com/VibeInAMajor/enterprise-ai-development-pipeline/blob/955fd049949d3fc462d555be14774e4b255aa15c/tests/pipeline/test_semantic_restore_delta_lifecycle.py) | model profile mismatch and stale target repair scenarios |
| [`LICENSE.md`](https://github.com/VibeInAMajor/enterprise-ai-development-pipeline/blob/955fd049949d3fc462d555be14774e4b255aa15c/LICENSE.md) | literal port requires owner permission |

**Reuse decision gate:** compare current component to donor behavior, list reusable algorithm/contract, incompatibilities and the exact owner of PostgreSQL/model/tokenizer state. Code copying requires permission under [donor LICENSE](https://github.com/VibeInAMajor/enterprise-ai-development-pipeline/blob/955fd049949d3fc462d555be14774e4b255aa15c/LICENSE.md); otherwise independently implement compatible behavior and port test **scenarios**. Existing completed Workbench components must not be replaced without a measurable reason.

## J. Implementation Requirements — ordered blueprint

1. Map source fingerprints and exact embedder input composition to define compatibility including heading and task instructions.
2. Compute deterministic diff using structural anchors and bounded matching; repeated identical paragraphs remain distinct occurrences.
3. Implement tenant-scoped immutable vector reuse lookup and new version references inside transactional generation workflow.
4. Run EmbeddingPort only on misses, publish semantic generation only after eligible coverage completed, leave old active on failure.
5. Test 100-chunk one-edit, same body different heading, tokenizer/model change, repeated paragraph, tenant copy, concurrency and restart.
6. Report measured GPU requests/tokens avoided and quality/citation stability; explicit full reindex fallback on incompatible state.

### J7–J14. Detailed, source-grounded implementation handoff — 2026-11-23

**Step J7 —** Introduce SourceObservation/SourceDelta strictly scoped to `(workspace_id,source_id,namespace)` and cryptographic source + parser/chunker/model profile hashes; compare only exact content, not mtime alone. A deletion or rename event requires an authorized observed source list, not intuition from one upload.

**Step J8 —** Adapt donor `plan_chunk_delta(source_id, previous_members, current_chunks, compatible, verified_point_ids, representation_profile)` into provider-neutral Workbench `plan_chunk_reuse` over immutable existing Chunk occurrences and prepared content. Preserve `deque` multiset matching for repeated identical passages.

**Step J9 —** Do not copy donor `physical_vector_identity` (Qdrant-specific); replace the reusable-vector key with `(workspace, full embedding model input digest, model/profile version, dimension, normalization)` and verify vector row actually exists in PostgreSQL before reuse.

**Step J10 —** Use donor `DocumentDeltaLookup` direct version/identity lookup pattern to avoid scanning all chunks or hashing whole corpus per source update; co-design with INDEX-001 persisted generation, not another O(N) snapshot scan.

**Step J11 —** Treat shifted page/line as **new provenance** with old embedding values only if full model input unchanged. Two copies of an identical paragraph must retain independent `chunk_id`, source offsets and citation; identical text is not permission to inherit old ACL.

**Step J12 —** Implement unit cases NEW, UNCHANGED, CHANGED, DELETED, RENAME, METADATA/ACL, PROFILE_CHANGE. A rename in content-store is metadata-only only when workspace/source rules permit; no fabricated rename inferred from coincidentally same bytes.

**Step J13 —** Document provider reuse assumptions and exact caller boundary: `PostgresPersistence` owns vector checks and generation commitment; DeltaPlanner is pure; content matching never causes direct Qdrant/SQLite import.

**Step J14 —** Measure one paragraph/method edit on 100-chunk Markdown/Python/PDF fixtures; require expected vector call reduction but no source-index inconsistency, cross-tenant leak or profile-mismatch reuse. Port donor test **scenarios**, not donor whole test runtime.

**Mandatory dependency handshake:** [EMBED-002](completed/TASK-RAG-EMBED-002-durable-embedding-ingestion-and-backfill.md) supplies durable vector jobs; [INDEX-001](completed/TASK-RAG-INDEX-001-persisted-revision-and-consistent-search-snapshots.md) supplies source generation; planner must not bypass TPM-001.

### Local concept drift and correction-window replay — 2026-11-26

Use [quality/content plan](quality/RAG_QUALITY_AND_CONTENT_UNDERSTANDING_PLAN_2026-11-26.md) sections 4.4/4.7. Replay bounded source revisions with tracked entities, unchanged/paraphrase controls and changed definitions using same pinned embedding profile: compute 1-cosine distribution and correlate with actual retrieval/fact changes. Drift is diagnostic, not a replacement for exact content/profile digest or an automatic full reindex. Record accepted update, stage completion, active publication and first sustained correct retrieval using declared polling interval, stale counts and censored failures; later answer correction separate. Preserve prior valid generation on failed update. No enterprise monitoring infrastructure required.

## K. Security / Governance / Observability

Server-derived WorkspaceContext and FORCE RLS are required. Never log original source/asset text, credentials, embedding vectors, model prompts, token secrets or unsafe user paths. Content and model outputs are untrusted data. Use bounded CPU/GPU/network/provider work, safe error codes, trace/job/profile revisions and retention; cross-tenant, canceled, stale and resource-exhaustion tests mandatory.

## L. Testing / Evaluation / Runtime Verification

100+ chunk baseline, one edit => expected >=95 unaffected vector reuse when model input unchanged; 0 reuse for incompatible model profiles, no cross-tenant leakage, duplicates/source spans, source update race, restart. Measure real model calls, reindex duration and Recall@k.

Run the existing Hatch app-specific check/test/types scripts on disposable test data, plus web typecheck/test/build for any UI changes. Distinguish mocked failures from real operator qualification; no invented timings.

### L.1. Reuse-specific test migration and verification

- [x] 100-chunk one edit: >=95 compatible unchanged vectors reused; code AST method insertion, duplicate passage add/remove, changed heading/prefix, model digest change (0 incompatible reuse), source ACL change, tenant B identical source (no reuse).
- [x] Source update interrupted before version activation and after vector batch, late result, restart with partial embedding cache, unknown physical availability, deleted source cleanup and read during reindex.
- [x] Golden source/chunk version and provider invocation counter proof; compare inherited/rebuilt output to full reindex and check RLS and exact citations.

**Proof requirements:** record donor behavior source commit, recipient code and exact executed test commands. Donor unit tests **do not** demonstrate recipient functionality; recipient CI evidence must exercise the actual PostgreSQL/TEI/client paths. Capture a fixture-vs-runtime result matrix, error correlation and no-secrets logs.

## M. Acceptance Criteria

- [x] Only exact compatible model input fingerprints allow reuse
- [x] One small edit reuses >=95 unchanged vectors under stable structure
- [x] Any model/tokenizer/instruction change invalidates affected vectors
- [x] Duplicate source occurrences retain independent citations
- [x] No foreign tenant vector reuse
- [x] New index generation publishes only after full required vector coverage
- [x] Actual saved tokens/inference time measured
- [x] All source/SQL/embedding regression tests pass

- [x] Donor plan_chunk_delta duplicate-occurrence and physical-existence semantics explicitly mapped to PostgreSQL, not copied Qdrant APIs
- [x] Donor test_chunk_level_repository_delta and test_rag_chunk_delta_runtime scenarios reproduced independently in recipient tests
- [x] Reused vectors cannot inherit stale source/page/ACL/tenant metadata; new occurrence citations remain correct
- [x] A missing/invalid vector or incompatible model/processing profile always requires new inference rather than optimistic reuse

- [x] Version replay reports drift controls, actual correction windows and stale counts, zero stale active-version results after publication, with no fake answer/SLA claim.

## N. Documentation / Migration / Compatibility / Rollback

Delta reuse is a gated optimization. Disable it to perform full versioned reembedding while retaining old source/index generations. No destructive migration or modification to existing evidence bytes.

## O. Mandatory Completion Checklist

- [x] Recheck source/architecture ownership before coding.
- [x] Reuse existing parser/chunker/source publisher and provider-neutral ports.
- [x] Contracts, auth, bounds, versions and failure states tested.
- [x] Measured evaluation/gold data and negative cases recorded.
- [x] No silent fallback, wrong score or partial ready claim.
- [x] Retry, rollback, source/asset preservation tested.
- [x] Hatch/SQL/browser regression suites executed and outputs linked.
- [x] Operator documentation and capability gates updated truthfully.
- [x] Modified file paths, resulting commit and safe evidence linked.
- [x] Task stayed PROPOSED until the final qualification and live document checks passed.

**A–O scope change rule:** if a new migration, provider or authorization boundary is needed, revise the task before implementing.

## P. Completion and measured acceptance — 2026-12-03

The [runtime report](evidence/delta-2026-12-03/report.md) and [recipient code-hash manifest](evidence/delta-2026-12-03/isolated-runtime.json) qualify the completed implementation on branch `ui` from baseline `c7b96d3`. The delivery message records the resulting Git commit; the code manifest avoids a self-referential commit hash inside this artifact.

| Gate | Actual recipient evidence |
| --- | --- |
| Exact compatibility, duplicates, bounded source observations and AST method insertion/line shifts | [23 planner tests](../apps/workbench/ingestion/tests/test_delta_indexing.py); [SQL/worker regression summary](evidence/delta-2026-12-03/backend-summary.json) |
| One edit among 100 chunks | Real Markdown and Python parsers; PDF/table DTO with explicit fake producer: each **99 reused / 1 generated input**, actual SQL and TEI |
| Duplicate addition/removal | **101 reused / zero generated**, then **100 reused / zero generated**, independent IDs/spans |
| Profile/tokenizer/instruction/prefix and tenant isolation | Actual scoped SQL negative controls; tenant B generates all 100 edited-version inputs; no requests dispatched under a falsely attested model identity |
| Full reindex comparison | All 100 edited-version formatted inputs paired with a cold independent tenant run; 5520 actual provider tokens / 13 requests versus delta 56 tokens / one request; worker wall 8.047 s versus 2.015 s |
| Partial work, restart, missing/invalid physical values and late results | Real owned PostgreSQL restart **308/400 NOT_READY → 400/400 READY**; actual SQL failure/race/repair tests; immutable previous generations and originals retained |
| Drift and correction windows | Frozen factual-edit Recall@5 **1.0 → 1.0**; first correct 2.484 s, sustained 2.937 s, zero stale results; paraphrase control **2/3**, explicitly retained as a quality limitation |
| Existing local document | ENGINEERING comment update: **14 reused / 1 generated**, 83 actual indexing tokens, 3028 avoided native-token workload; **generation 127 → 128, 710/710 READY**; all 48 other source versions unchanged |
| New index and original evidence available | Actual lexical HTTP and internal exact-vector diagnostic return new version at rank 1; [browser downloads](evidence/delta-2026-12-03/browser.json) match both original hashes, differ by only the inserted comment and show current/previous versions at 1440/390 px |
| Regression and quality checks | Full backend **1845 passed / 4 explicit skips** before final SQL optimization; final affected SQL/Dense suite **49 passed**, planner **23 passed**, harness/stage **15 passed**; Ruff/mypy pass, including all 215 app files |

The changed document is still parsed/chunked as a complete source version; only embedding misses incur inference. The ordinary API remains lexical, while the complete internal semantic generation is independently qualified. Dense HTTP activation, GPU kernel-time savings, PDF extraction/VLM qualification and a universal paraphrase quality guarantee are not claimed. Pure deletion/ACL observations and retained history follow the authority reconciliation above. No migration or new authorization boundary was introduced.

Operator recovery, source-scoped commands and `--no-vector-reuse` are documented in [incremental embedding reuse](../docs-website/docs/architecture/incremental-embedding-reuse.md). Final browser proof and safe measurements are committed with the task; original source bytes, vectors, credentials and raw run logs are excluded.
