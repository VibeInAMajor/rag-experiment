# Structured content and immutable originals

The opt-in content extension persists a version-owned graph alongside the existing chunks. `ParsedDocument` and its format adapters remain the extraction boundary; `prepare_content` verifies that handoff and maps it to application-owned records. Search still reads `workbench.chunks` and retains its existing scores and response shape. This foundation does not run OCR, a vision model or a Mermaid parser.

```mermaid
flowchart LR
    V[SourceVersion] --> E[DocumentElement]
    E --> R[ContentRepresentation]
    V --> A[DocumentAsset metadata]
    A --> B[Private immutable bytes]
    C[Existing Chunk] --> L[ChunkEvidenceLink]
    L --> E
    L --> R
    L --> F[EvidenceReference]
    F --> A
```

## Ownership and trust

`apps/workbench/content/content_models.py` defines frozen, strict, bounded contracts. Workspace, source and version are present on every graph record. Parent and related-element links preserve occurrence identity. Parser kinds reuse `ElementKind`; document/page/table/visual kinds are persistence vocabulary and do not qualify an upload format.

| Record | Purpose |
| --- | --- |
| `DocumentElement` | One structural occurrence, ancestry, observed coordinates and verification state |
| `ContentRepresentation` | A separately typed original, extracted structure, search projection or unverified inference |
| `DocumentAsset` | Immutable byte hash, length, media type, derivation and private storage identity |
| `EvidenceReference` | An exact version-bound target and integrity hash |
| `ChunkEvidenceLink` | Existing chunk to representation/element mapping, with a separate original excerpt |

Migration `0006` adds five normalized graph tables. Separate tables allow multiple representations and assets per occurrence, many chunk links, composite foreign keys and immutable references. Their bounded JSON records preserve typed fields; normalized identity columns enforce SQL ownership. They do not create another source table or searchable corpus. FORCE RLS and the existing app role protect every table. Historical chunks receive no invented mappings or reconstructed originals.

Representations carry `schema_id`/`schema_revision`, typed nullable fields, extraction method, processor/model/prompt revisions and input hashes. Unknown values remain null. `model_inferred` values remain `unverified`; confidence never grants trust or access. The deterministic field projection skips nulls without changing provenance. For example, a description can coexist with observed structure on one element:

```json
{
  "representation_kind": "model_description",
  "provenance_kind": "model_inferred",
  "verification_state": "unverified",
  "status": "unverified",
  "schema_id": "diagram-description",
  "schema_revision": "1",
  "fields": [{
    "name": "direction",
    "field_type": "string",
    "value": null,
    "nullable": true,
    "provenance_kind": "model_inferred",
    "verification_state": "unverified"
  }]
}
```

This is an illustrative representation fragment; publication additionally requires scoped IDs, payload, processor identity and validated graph references. It does not invoke a model.

## Coordinates and exact originals

Source locators explicitly declare bytes, decoded codepoints or lines, plus original versus derived-projection coordinates. UTF-8 text codepoint offsets use the existing UTF-8-sig decoded source. The original asset retains the BOM, CRLF and all uploaded bytes. Markdown's existing copy map preserves original envelopes separately from cleaned projection offsets. PDF offsets describe extracted text; observed page boxes include coordinate frame and page dimensions. No PDF binary character offset or missing page number is guessed. Geometry alone does not establish visual understanding.

A whole-document container owns a chunk that spans several parsed occurrences; otherwise the narrowest containing element owns it. Existing chunk content and ranking remain unchanged. Original excerpts and derived search projections remain separate.

Evidence routes use the requested source/version and never follow the active-version pointer. The same authorized reference continues to resolve after replacement. A mismatched version is a conflict; foreign/missing targets reveal no bytes. The returned asset descriptor contains byte identity and geometry, with no storage path or key. Downloads use an inert attachment, `nosniff`, `no-store`, a verified SHA256 ETag and an optional single bounded byte range.

## Document version history

Live Documents includes a **Versions** tab for the selected source. It lists the current and previous published versions newest first, their creation dates, identities and retained original sizes. **Load older versions** requests the next bounded page. An absent historical original is shown as unavailable; no source bytes are reconstructed from indexed text.

`GET /api/v1/workspaces/{workspace_id}/sources/{source_id}/versions` accepts `limit` (default 25, maximum 100) and an optional `after_version_id` scoped to that source. The response contains `items` and `next_after_version_id`; only active/superseded versions are listed. `content_sha256` is null for legacy non-SHA256 hashes. Original availability is checked against the configured byte store. The list remains useful without a byte store.

`GET /api/v1/workspaces/{workspace_id}/sources/{source_id}/versions/{version_id}/original` downloads the exact retained root original whose hash matches that version. It reuses integrity checks, workspace authorization and inert attachment/Range handling. Derived crops and model representations are never substituted. The browser uses the shared API client, validates the bounded download and shows recoverable failures. Selecting another source or leaving the view cancels unfinished work. Search results and Preview are unchanged; this extension needs no additional migration.

## Publication and recovery

The local `AssetStorePort` implementation uses an operator-owned root outside served web assets. Scoped directories are derived by the server; storage references are opaque. It rejects traversal, symlinks, Windows junctions and reparse paths, bounds each asset to 8 MiB and verifies the full hash before serving a range. Equal content in different workspaces remains separately scoped. File fsync and atomic rename persist bytes; Windows does not provide directory fsync through this adapter.

Normal ingestion stages, verifies and finalizes the bytes before entering the existing SQL publication transaction. That transaction inserts the complete graph and chunks before switching the active version and completing the job. A failed byte write therefore cannot activate a new version. Failed SQL or cancelled preparation can leave an unreferenced blob. There is no distributed transaction. An explicitly staged producer record can be repaired idempotently on authorized resolution; absent or corrupted bytes always fail closed.

Existing request fingerprints and same-byte replacement behavior are preserved. Enabling evidence does not backfill an old version: a same-byte update can remain `unchanged`, and its newly prepared unused asset becomes an orphan. Published originals and metadata are retained. Disabling the feature leaves both intact.

## Operator rollout and retention

For persistent local startup through `start.ps1`, store `WORKBENCH_ASSET_ROOT=<absolute private directory>` in the existing ignored `apps/workbench/postgres/.env`. Its allowlisted loader passes both the app DSN and asset root to the API worker; admin credentials remain opt-in. Use `./start.ps1 -RestartApi` after changing the root. An environment variable set only in an interactive shell does not persist across future launcher sessions.

Use the existing separate migration administrator, then configure the app role and private root explicitly:

```powershell
. ./apps/workbench/postgres/use-dev-env.ps1 -IncludeAdmin
hatch run workbench-api:db-migrate
$env:WORKBENCH_ASSET_ROOT = 'C:\PrivateData\rag-originals'
hatch run workbench-api:serve
```

Startup performs no migration or backfill. Without `WORKBENCH_ASSET_ROOT`, the extension stays disabled. `features.original_evidence` is advertised only when both private storage and the scoped schema are ready. Availability is checked per reference on every read; a capability does not imply originals for historical chunks. Existing v1 `original_content_available` remains false for compatibility; use the evidence routes for this separate contract. The current server-resolved development workspace and trusted-host/origin boundary remain local development authorization, with SQL RLS underneath.

Back up the PostgreSQL graph and blob root together. The local adapter relies on private operator filesystem permissions and host/disk encryption; `encryption_metadata_ref` is descriptive metadata, not encryption performed by this feature. No cloud account or GPU is needed.

Orphan inspection is explicit and dry-run by default. It requires the app DSN/root above and an exact scope:

```powershell
hatch run workbench-api:python -m apps.workbench.content.retention --source-id SOURCE_ID --version-id VERSION_ID
```

The default grace is 86,400 seconds; `--grace-seconds` cannot be below 3,600. SQL reference-check errors stop cleanup. To remove confirmed expired orphans, stop every writer sharing the root, repeat inspection, then add `--apply --writers-stopped`. Each deletion repeats the reference and age checks. Referenced assets, including superseded originals, are never collected. There is no scheduled deletion or content-deletion UI.

Rollback removes `WORKBENCH_ASSET_ROOT` and restarts the API. Preserve schema, bytes and backups; do not downgrade or delete the corpus. OCR, visual-analysis and Mermaid successors can produce the same validated graph with their own versioned schemas, original locators and inference state after their separate parser/quality gates.

## Verification

Run the existing scoped tests with explicit disposable database DSNs. `scripts/workbench_content_probe.py` additionally creates its own pinned PostgreSQL container, private temporary blob root and real API child process. It uploads the existing `docs-website/ENGINEERING.md`, publishes a replacement with an added comment, and proves the old and new byte hashes remain distinct. Synthetic binary and exact Mermaid source fixtures each provide two elements and three representations, including explicitly unverified inference. It restarts both the API process and its owned database container, repeats exact HTTP downloads and removes only its own infrastructure:

```powershell
hatch run workbench-api:python -m scripts.workbench_content_probe
```

The proof does not modify the repository document or operator corpus and does not qualify delta indexing, OCR or Mermaid parsing. See the [task and measured qualification record](../../../tasks/TASK-RAG-CONTENT-001-structured-elements-representations-and-original-evidence.md).
