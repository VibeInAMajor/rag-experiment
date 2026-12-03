# TASK-RAG-CONTENT-001 — Structured elements, multiple representations, and immutable original evidence

**Created:** 2026-11-23  
**Updated:** 2026-12-03  
**Status:** COMPLETE — implementation and qualified local proof on branch `ui`; rollout remains opt-in  
**Priority:** P0 — prerequisite for trustworthy multimodal ingestion  
**Dependencies:** completed TASK-RAG-PARSE-001, TASK-RAG-CHUNK-001, TASK-RAG-002, TASK-DB-001; coordinate with active TASK-RAG-CHUNK-003  
**Repository snapshot inspected:** 522c2cb38aff746e65a8f04ea48d88d3695fc5a9  
**Target:** tasks/TASK-RAG-CONTENT-001-structured-elements-representations-and-original-evidence.md

## A. Title

Establish one provider-neutral, workspace-scoped document element and representation contract supporting original bytes/visual assets, structural relationships, derived descriptions, retrieval projections, and verifiable provenance. This is the foundation for OCR, PDF diagrams, Mermaid, and evidence resolution.

## B. Context / Problem

Current ingestion persists searchable text chunks, but does not preserve a general relation between a structural element, original evidence bytes, observed OCR/layout facts, model-generated descriptions and the chunks derived from them. A diagram cannot be reliably reconstructed from an LLM caption; a table excerpt cannot serve as the original source; an image filename is not an authorized evidence reference. Existing PDF work already projects text/heading/caption/table blocks, but its data model cannot represent full visual graphs and immutable original assets.

The required product model is: Document -> Structured Elements -> Multiple Representations -> Searchable Chunks + Original Evidence. One source element may have raw, OCR, structure, searchable description and image representations; these must remain distinguishable and all tie back to an immutable source version. Rendering and retrieval must not promote an inferred edge or generated claim into an observed fact.

## C. Current Repository State

### C0. Source and parser-family status reconciliation

**Current reinspection, 2026-12-03:** the original inventory below describes the pre-implementation snapshot. The current extension lives in `apps/workbench/content/`, `postgres/postgres_content.py` and `api/content_http.py`; migration `0006_document_content` follows the existing index/profile/embedding revisions `0003`–`0005`. PDF text-layer ingestion and source-mapped Markdown cleanup already exist and are reused. The exact current contracts and rollout are documented in [immutable originals](../docs-website/docs/architecture/original-evidence.md).

**Source reinspection 2026-11-23 / ownership correction:** [PARSE-001](completed/TASK-RAG-PARSE-001-format-detection-and-parser-registry.md) and TXT/Markdown/Python ingestion are implemented. [parsing.py](../apps/workbench/parsing/parsing.py) already defines immutable **transient** `ParsedElement`/`ParsedDocument`; [parser_registry.py](../apps/workbench/parsing/parser_registry.py) owns `ElementKind` and format classification. [local_sources.py](../apps/workbench/sources/local_sources.py) provides a narrowly guarded registered host-local original file hint/reveal, but not a general durable `DocumentAsset` byte store. No `ContentRepresentation`/blob-backed EvidenceResolver schema is implemented. CONTENT-001 must **map from** the existing parser output, not create another parser system.

| Actual source | Inspected current fact | Reuse / gap |
| --- | --- | --- |
| [parser_registry.py](../apps/workbench/parsing/parser_registry.py) | FormatId, ElementKind and ParserDescriptor have reviewed TXT/Markdown/Python parsers; PDF remains planned in the registry. ElementKind currently includes paragraph/heading/protected_raw/python_source. | Extend one approved vocabulary; do not create another format detector or pretend PDF upload is qualified. |
| [parsing.py](../apps/workbench/parsing/parsing.py) | Immutable InspectedSource, SourceSpan, ParsedElement, ParsedDocument and ProcessingClassification; Markdown fenced blocks become protected raw spans. | Build on source spans and parser provenance, not arbitrary SDK objects. |
| [models.py](../apps/workbench/persistence/models.py) | WorkspaceContext, Source, SourceVersion, Chunk, PersistencePort; Chunk has page and JSON metadata, optional embedding. | Keep existing content table and existing publication port; add source-element/asset/representation ownership. |
| [postgres.py](../apps/workbench/postgres/postgres.py) and [postgres_ingestion.py](../apps/workbench/postgres/postgres_ingestion.py) | Tenant-scoped records, active-version publication, durable ingestion jobs. | Extend publication via the same transaction owner; never dual-write an independent corpus. |
| [migrations/0001_initial.up.sql](../apps/workbench/postgres/migrations/0001_initial.up.sql), [0002_ingestion_jobs.up.sql](../apps/workbench/postgres/migrations/0002_ingestion_jobs.up.sql) | Existing applied schema and job migration. | Introduce a NEW additive migration after 0002; never rewrite either applied revision or drop customer data. |
| [pdf_models.py](../apps/workbench/parsing/pdf/pdf_models.py) | PdfPage/PdfBox/PdfCell/PdfBlock(kind text, heading, caption, table) and bounded PdfDocument. | Adapt its actual pages/boxes/tables, without claiming diagram or OCR objects already exist. |
| [pdf_parser.py](../apps/workbench/parsing/pdf/pdf_parser.py), [pdf_worker.py](../apps/workbench/parsing/pdf/pdf_worker.py), [pdf_assets.py](../apps/workbench/parsing/pdf/pdf_assets.py) | Offline, quota-limited Docling subprocess, model asset manifest and text-layer-oriented PDF extraction in progress. | Keep worker isolation; augment only after format capabilities pass separate tests. |
| [ingestion.py](../apps/workbench/ingestion/ingestion.py), [ingestion_http.py](../apps/workbench/api/ingestion_http.py), [chunking.py](../apps/workbench/chunking/chunking.py) | Existing bounded upload, jobs, chunking and scoped publishing. | Reuse; new representation projections feed this path, not a second upload backend. |
| [content-aware architecture](../docs-website/docs/architecture/content-aware-chunking-strategy.md) | Structural parsing and token-budgeted chunk policies; multiple representations and original binary evidence not yet a full persisted contract. | Add an explicit architecture section and cross-task links. |

The original inspected snapshot contained no application-owned DocumentAsset/ContentRepresentation persistence schema, authorized original asset retrieval API or model-neutral evidence link registry. These historical gaps motivated this task; they were rechecked against the current tree before implementation.

## D. Goal

An application service can stage original source bytes or a verified derived crop, register immutable version-scoped elements, associate multiple typed representations with one element, project authorized text chunks, and retrieve the **exact** original asset through a scoped evidence reference. All links survive API/DB restart and publishing a newer source version; previous revisions remain immutable. No VLM/OCR inference is performed by this foundation.

## E. Scope

1. Define typed app-owned DocumentElement, ContentRepresentation, DocumentAsset and EvidenceReference models with strict IDs, kind/status/trust vocabulary and provenance.
2. Record parent-child and optional graph-element relationships. Do NOT assume that every representation is a graph; one PDF can have text, tables, diagrams and pictures on the same page.
3. Introduce one AssetStorePort with explicit local-development durable implementation and path/key constraints; future object-store implementations MUST satisfy the same contract. Original bytes and visual crops are bytes, not PostgreSQL giant text columns or base64 in Chunk.metadata.
4. Define PostgreSQL metadata, composite workspace/source/version foreign keys, active-version checks, immutability and row-level security through an additive migration named by the next available revision after 0002.
5. Attach existing searchable Chunk records to representation and element IDs through a small reviewed mapping or additive fields; maintain existing lexical query compatibility.
6. Define bounded artifact staging/publication/cleanup semantics across SQL and blob storage: no false claim of distributed atomicity.
7. Establish a deterministic low-cardinality error taxonomy, capability flags and contract tests; retain all current TXT/Markdown/Python behavior.

## F. Non-Goals

No OCR run, no VLM call, no Mermaid parser, no PDF parser replacement, no code execution, no new vector database, no arbitrary graph runtime, no object-storage cloud account requirement, no content deletion UI and no answer-generation feature in this task. Provider-neutral contract does not imply that multimodal retrieval works today.

## G. Architecture / Boundaries

### G0. Explicit PARSE/CONTENT ownership contract — no duplicate parsing/persistence

- **Input owner:** format adapters in [PARSE-002](TASK-RAG-PARSE-002-office-and-web-document-parsers.md), [PARSE-003](TASK-RAG-PARSE-003-tabular-spreadsheet-parsers.md), [PARSE-004](TASK-RAG-PARSE-004-structured-data-and-devops-parsers.md) and [PARSE-005](TASK-RAG-PARSE-005-conversations-and-transcripts.md) produce bounded, verified `ParsedDocument/ParsedElement` and source-specific offsets. They do NOT create `DocumentAsset`, `ContentRepresentation`, `EvidenceReference` or new tables.
- **This task's owner:** map `ParsedElement` → immutable persisted `DocumentElement` under `SourceVersion`, preserve kind/span/structure and confidence, create **one** source-version/tenant-scoped asset/representation store and link existing `Chunk` records. There is exactly **one** persistent element owner; `ParsedElement` is an in-memory extraction DTO, not a competing DB entity.
- **Schema coordination:** extend [parser_registry.py](../apps/workbench/parsing/parser_registry.py) `ElementKind` centrally for truly supported format-specific kinds, or document a stable mapping at the app boundary; do not create conflicting, separately evolving parser type registries.
- **Existing local source:** optionally reference version-scoped [LocalSources](../apps/workbench/sources/local_sources.py) registration as a discovery hint after security review; it does not make uploaded originals available byte-for-byte. Never silently claim `original_content_available=true` in current v1 API.
- **Handoff:** PARSE tasks may reach Gate P (lexical chunks and truthful offsets) before this task. Gate E (immutable original evidence and representation APIs) requires CONTENT-001 and [CONTENT-005](TASK-RAG-CONTENT-005-original-evidence-resolution-and-grounding.md). Do not force all Office/CSV parsers to implement the AssetStorePort before their initial lexical qualification.

Affected: [x] domain contracts, [x] application orchestration, [x] storage port, [x] PostgreSQL metadata, [x] retrieval provenance, [x] security, [x] observability, [x] local infrastructure and docs; [ ] agent runtime. Dependency direction: parser / OCR / VLM / Mermaid adapters -> app-owned Element/Representation contracts -> existing ingestion and persistence ports -> PostgreSQL plus an AssetStorePort implementation. Retrieval continues to use current Chunk and postgres-fts-baseline until independently qualified extensions exist.

Proposed ownership graph:

    SourceVersion
      -> DocumentElement (page, block, table, diagram, graph)
            -> ContentRepresentation (original, observed_text, graph, derived_description, retrieval_text)
            -> DocumentAsset (original PDF/image/crop or exact Mermaid source)
            -> ChunkEvidenceLink -> existing Chunk
      -> EvidenceReference (workspace/source/version/element/representation/asset/locator)

Only server-resolved WorkspaceContext grants any read or write. UI-supplied graph node/filename/path is never an asset or workspace authority.

## H. Contracts / Interfaces / Data Model

**DocumentElement**: element_id, workspace_id, source_id, version_id, parent_element_id?, kind (paragraph, heading, table, figure, diagram, chart, code, page, mermaid), sequence, origin type, source_span? (byte/codepoint/line with explicit unit), page_range?, bbox? (coordinate frame and page size required), verification_state (observed/unverified/reviewed), processing_revision and warnings[]. Unknown geometry is null, never page 1 by guess.

**ContentRepresentation**: representation_id, element_id and source/version scope, representation_kind (original_source, OCR_text, extracted_structure, structured_graph, deterministic_summary, model_description, retrieval_projection), encoding/content_type, inline bounded text OR asset_id, provenance_kind (direct_source, deterministic_parse, model_inferred, human_verified), processor_id/revision, input evidence hashes, structured schema version, confidence? (not a permission or an automatic truth signal), status (ready/unverified/failed). It MUST be possible to distinguish an OCR observation from a VLM inference in API and audit.

**DocumentAsset**: asset_id, workspace/source/version scope, content_sha256, media_type, byte_length, storage_ref (internal opaque, NEVER client-controlled path), derivation_parent_asset_id?, crop bbox/page?, storage_state (staged/committed/orphaned), retention_class, encryption metadata reference. Exact original PDF bytes or Mermaid code bytes retain their original hashes. Deduplication MUST respect tenant boundaries even for equal hashes.

**EvidenceReference**: evidence_id, element_id, representation_id?, asset_id?, workspace/source/version, optional page/box/line span, processing revision and integrity hash. Resolved evidence must match the same source/version as the retrieved chunk. A stale evidence ID must not redirect to a newer active version.

**Chunk evidence mapping**: existing chunk_id -> exact version-owned representation_id and element_id (many-to-one allowed); a retrieval projection may include derived context but MUST keep the original excerpt separate. Avoid duplicating long original bytes in metadata.

AssetStorePort: put_staged(content, scope, media_type) -> staged ref; read(scope, ref, bounded_range?) -> verified bytes; commit(ref) and discard(ref); integrity verify and scoped stat; no raw filesystem paths or pre-signed public links exposed to clients. The local adapter must use an operator-controlled storage root outside public web assets, path traversal protection, atomic rename/fsync where supported and crash recovery.

**Critical commit semantics:** SQL and asset store cannot form one atomic transaction. Stage + verify assets first, transactionally commit evidence records and active source-version linkage, then mark/repair storage state via idempotent recovery. Fail closed on uncommitted/missing assets; scheduled orphan cleanup ONLY after a safe grace interval and referential checks. Never return a successful citation for a missing blob.

## I. Repository Files / Components Impacted

CREATE app-owned content_models.py, asset_store.py, postgres_content.py (or narrowly extend existing persistence owner), tests/test_content_contracts.py, tests/test_content_assets.py, tests/test_content_migrations.py, and a new additive SQL/Alembic revision after 0002. MODIFY minimally persistence.py, postgres_ingestion.py, ingestion.py, ingestion_http.py, contracts.py, openapi.json where new evidence capabilities require them, and content-aware-chunking-strategy.md plus API README. REVIEW pdf_models.py/pdf_parser.py for adapter boundaries; do not modify them merely to satisfy this foundation.

MUST NOT modify haystack/ upstream, existing 0001/0002 migrations, current lexical ranking scores, Preview fixtures, or parser registry qualification gates in this task. If schema design requires a second document table or breaking SearchResponse, update task scope and approval first.

## J. Implementation Requirements

### Current implementation decisions — 2026-12-03

Reinspection uses baseline `07705b1`, which preserves the pre-existing working tree. Applied migrations now extend through `0005`; this task adds `0006` without changing earlier SQL. PDF text-layer parsing and source-mapped Markdown projection already exist. Their original and extracted-projection coordinates must remain distinct. Existing `ParsedDocument`, `PreparedChunk`, upload reservation and the single PostgreSQL publication transaction remain the owners; there is no new parser or search store. A `document` container element represents a whole-source occurrence when one existing chunk spans several parsed elements.

Blob publication is deliberately finalized and integrity-checked before SQL publication. This refines H's proposed SQL-before-finalization ordering to satisfy M's requirement that an asset-write failure cannot activate a partially available version. The SQL transaction atomically commits the content graph, chunks and active version. A failed SQL commit can leave an unreferenced committed blob; grace-delayed, reference-checked cleanup detects it. Resolution also supports repair of explicitly staged records for interrupted producers. Neither ordering provides distributed atomicity. Existing v1 `original_content_available` remains false; the new opt-in evidence capability and version-scoped routes describe availability independently. Historic snippets are never backfilled into originals.

The user's initial delta/index request was explicitly withdrawn; indexing changes and delta qualification are outside this task.

The full regression run exposed two embedding-test assertions that equated `migrate(...).revision` with historical head `0005`. They now use the authoritative `HEAD_REVISION`; the explicit pre-upgrade `0004` setup, historical checksum checks, lexical preservation and empty semantic-coverage assertions remain in place. No retrieval or qualification gate changes.

Adapter consistency review reuses the existing `chunking._validate_source` handoff validator and adds graph-specific checks before staging. Markdown structure retains both original and derived offsets. PDF structure preserves table cells/counts, headings, nullable caption and observed visual geometry; visual regions receive no semantic claims or extra searchable chunks. The existing parser permits a one-point PDF coordinate tolerance, so `ContentBox` preserves that same declared PDF frame tolerance; pixel geometry remains strict. Aggregate element bounds accommodate the already accepted PDF block/visual counts. The downstream CONTENT-004/005 contracts were rechecked: exact source assets and version locators remain their handoff, while Mermaid parsing, semantic verification and retrieval-time evidence bundles stay separate.

### J1 — inspect, draw schema and prove no duplication
Review all C paths and existing migration checksums. Inventory all current source/version/chunk ownership and PDF structure fields; document the extension points and incompatible assumptions. Add the four typed models as strict, frozen/validated data. Define element kind and representation trust-state enums; no SDK/Docling/Pydantic model from an external provider should leak into the domain port.

### J2 — create storage and consistency guarantees
Add additive migration with scoped composite keys and enforced RLS. Introduce assets/elements/representations/chunk-evidence tables only where relationships cannot safely be represented in bounded metadata; cite why each table is necessary. Make original assets immutable. Implement workspace-scoped read/write under existing transaction/connection lifecycle. No schema mutation on API startup; ensure old seed/SQL tests still pass.

### J3 — implement AssetStorePort and lifecycle
Implement a durable local adapter with one small non-sensitive blob. Test duplicate hashes across workspaces remain separately authorized, source hash mismatches fail, path symlinks/traversal are rejected, and a crash after staging or after SQL commit recovers without showing unavailable evidence as success. Add separate operator-configured retention and garbage collection with dry-run default; preserve original data unless cleanup is proven safe.

### J4 — integrate existing chunk publication
Accept prepared element/representation graph from an **approved adapter only**, bind to UploadReservation/SourceVersion and attach evidence references transactionally to published Chunk rows. No partial active version with orphaned link. Preserve existing idempotency fingerprints and source version on failed conversion or missing asset. Distinguish structure-only, metadata-only and searchable-text outputs.

### J5 — expose a minimal secured read seam
Implement provider-neutral evidence lookups behind API auth and RLS (no anonymous blob URL). Add a narrow capability only when asset lifecycle and scoped retrieval tests pass. Document 404 missing/foreign, 409 version mismatch/incomplete, 503 storage unavailable, and 422 contract violations using the existing safe ErrorResponse envelope and actual FastAPI convention. Do not invent evidence for old chunks lacking links.

### J6 — publish compatibility and handoffs
Update architecture diagram, JSON schema examples, migration/retention runbook and successor interfaces for OCR/VLM/Mermaid. Provide a fake parser producer for unit tests and no dependency on real GPU or PDF files. Run end-to-end proof with a synthetic source, two elements, multiple representations, linked chunk and exact original bytes after database/API restart.

### Schema-driven representation extension — 2026-11-26

Use [quality/content plan](quality/RAG_QUALITY_AND_CONTENT_UNDERSTANDING_PLAN_2026-11-26.md) and the pinned Azure chart analyzer as design reference, not a provider contract. Extend existing element/representation ownership with schema ID/revision, field type, nullable unknowns, extraction method, model/prompt revision, exact original locator/evidence refs and verification state. Typed fields must be validated and projected deterministically for search; preserve original bytes, original offsets and separate derived projection offsets. Multiple representations of one occurrence retain common identity; do not duplicate search stores or promote inferred fields to observed. Local text enrichment experiment does not require this durable implementation.

## K. Security / Governance / Observability

Original files may contain secrets and personal data. Enforce workspace scope and app-role FORCE RLS on metadata, and equivalent access policy on bytes. Reject user-authored asset paths, SSRF URLs, HTML or executable representations; never log original files, OCR text, VLM descriptions, Mermaid payloads, credentials, encryption keys or vectors. Protect any later renderer with inert text defaults. Source text is untrusted evidence, not instructions. Bound byte count, decompression, asset count and API range reads. Operational logs: trace_id, workspace/source/version/element/asset opaque IDs, processor revision, safe error_code, duration/size, no payload. Explicit retention/encryption/backups and auditability of staged/orphaned assets. Treat confidence as a measured quality field, not authorization.

## L. Testing / Evaluation / Runtime Verification

Use existing Hatch workbench-api:check, workbench-api:test and workbench-api:types; scoped tests must use disposable PostgreSQL and a temporary asset root, never the operator's live data. Required matrix: 1) schema migrate populated 0002 -> new head and no-op rerun, 2) RLS cross-workspace source/asset/representation reads, 3) duplicate content tenant separation, 4) exact SHA256 original-byte roundtrip, 5) multiple representations for one element, 6) many-to-one chunk links, 7) missing/altered blob, 8) stage/commit/crash/orphan cleanup and source-version rollback, 9) API restart and DB restart with retained blob root, 10) malformed spans/boxes/oversized metadata, 11) old lexical/ingestion/regression tests. Include a test that a model_inferred representation is never mislabeled direct_source. Record actual SQL/HTTP/blob evidence and failure codes.

## M. Acceptance Criteria

- [x] All four typed contracts pass schema and forbidden cross-scope reference tests.
- [x] 0001 and 0002 histories remain byte-identical; additive migration upgrades an existing populated schema without data loss.
- [x] At least one exact original binary and one exact Mermaid source fixture can be stored and retrieved byte-for-byte with matching hash after restart.
- [x] One element can hold at least three distinguishable representations, including a model_inferred one that is NOT promoted to verified evidence.
- [x] Existing indexed Chunk maps to exact element/source/version/representation; retrieval ranking remains unchanged.
- [x] Failed upload/asset write never makes a partially linked new active version visible; orphan states are detectable and recoverable.
- [x] Cross-workspace and stale version attempts return safe failures with zero unauthorized asset bytes.
- [x] New features are advertised only after passing storage/auth readiness; no new embedding/GPU service required.
- [x] All relevant API, migration, source and restart regression gates have actual recorded outputs.

- [x] Typed schema and source/derived offset lineage tested, including nulls, conflicting/inferred fields and duplicate occurrence identity.

## N. Documentation / Migration / Compatibility / Rollback

New schema revision only; existing source/version/chunk identities and postgres-fts-baseline remain backward compatible. Historic chunks lacking evidence mappings may return explicit EVIDENCE_NOT_AVAILABLE; do not invent original assets. Migration/backfill of old content requires a separately approved policy and must not fabricate original bytes from retrieval snippets. Rollout: disabled-by-default representation/asset support, then qualified test workspace, then upload consumers. Rollback disables new routes/capability while preserving raw assets and metadata; do not delete customer blobs or run destructive downgrade. Future S3-compatible store, encryption-at-rest provider and automated retention are adapter implementations, not schema changes to core contracts.

## O. Mandatory Completion Checklist

### Authorized UI follow-up — 2026-12-03

The user requested a document-version list and downloads for the current and previous original. This additive follow-up leaves the completed foundation qualification above intact. The existing Live Documents details gain a Versions tab; Preview remains unchanged. A source-scoped history route returns active/superseded versions newest first, with bounded keyset pagination and honest nullable SHA256 for legacy records whose stored hash is not SHA256. The UI presents unavailable originals without inventing bytes. A version-original route resolves only a root original asset whose hash matches that exact version, reuses the byte-store integrity checks and inert attachment response, and never follows the active pointer. No schema migration, ranking change or backfill is introduced. Verification covers legacy absence, scoped pagination, exact current/previous downloads, UI request cancellation and real browser interaction against the existing local source.

**Follow-up COMPLETE:** [UI qualification](evidence/content-2026-12-03/version-ui.md) records 66 relevant backend tests, all 463 frontend tests, Ruff/mypy/format/build and actual browser downloads of current/previous ENGINEERING.md with independently matching SHA256. The local API/UI were updated through their existing launcher; no corpus mutation was required for verification.

- [x] Reinspect current repository and active PDF work before implementation; update C/I if materially changed.
- [x] Reuse current parser, upload jobs, active-version publication, Chunk and WorkspaceContext paths.
- [x] Confirm asset, representation, evidence and error contracts with downstream task owners.
- [x] Schema, byte store, recovery and authorization tests executed and evidenced.
- [x] No false atomicity or fabricated citation/trust claims.
- [x] Evidence lookup with exact original bytes succeeds after restart.
- [x] Old source, UI, lexical and migration tests pass.
- [x] Docs/rollout/rollback and unsupported capability states documented.
- [x] Update status to COMPLETE only with proof for every applicable M criterion.

### Final qualification — 2026-12-03

[Qualification report](evidence/content-2026-12-03/report.md) and [bound live evidence](evidence/content-2026-12-03/live-proof.json) record all M gates. Final full Workbench backend: **1786 passed, 4 opt-in GPU/benchmark skips**. Frontend: **451 passed**, typecheck/format/build passed. Ruff and mypy passed for all **209** Workbench Python files. Exact existing-document, binary and Mermaid originals survive a separate API-process and physical PostgreSQL-container restart. A producer that exits after SQL commit with staged bytes is repaired by the new reader. Real HTTP foreign/version/tamper/missing failures contain no unauthorized bytes. Migration checksums and proof implementation hashes were verified against the final source. The live operator corpus and main services were untouched. Full documentation website/browser smoke were not run; this task adds no UI interaction. Local-development auth and Windows directory-fsync limits remain explicit.
