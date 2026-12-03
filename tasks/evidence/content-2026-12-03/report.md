# Structured content and immutable originals — qualification

Date: 2026-12-03. Branch: `ui`. Pre-existing work was committed separately as `07705b1` (136 files). This implementation changes Workbench only; upstream Haystack, MAF and applied migrations `0001`–`0005` are unchanged. The initial delta/index request was withdrawn and is outside this qualification.

## Implemented ownership

- `apps/workbench/content/`: strict frozen records, typed nullable extraction fields, scoped local byte store, approved parser/chunker mapping, evidence verification and explicit dry-run orphan maintenance.
- `postgres/postgres_content.py` and new migration `0006_document_content`: five normalized tables with composite FK/RLS ownership, immutable records and protected evidence-bearing source hashes. The existing publication transaction owns graph, chunk, active-version and job publication.
- `api/content_http.py`, composition/configuration/contracts/boundary and generated OpenAPI: exact version-bound metadata/download routes, safe errors, optional Range and capability. No private storage key/path crosses HTTP.
- Existing ingestion maps current TXT/Markdown/Python/PDF outputs. Markdown preserves both coordinate systems. PDF retains table cells and observed geometry without OCR or visual inference. The current parser's one-point PDF geometry tolerance is preserved explicitly.
- Architecture/runbook, project map, sidebar, task and release note document rollout, recovery and successor handoffs. Test doubles and two stale embedding head assertions are updated for the additive persistence contract.

Reused: `ParsedDocument`/`ElementKind`, Markdown copy map, `chunking._validate_source`, `PreparedChunk`, `WorkspaceContext`, existing reservation/idempotency fingerprints, PostgreSQL transaction/publisher, app role/FORCE RLS, safe HTTP envelopes and migration ledger. There is no second parser or search store.

## Actual runtime proof

[Final machine evidence](live-proof.json) binds implementation file hashes, migration checksum, pinned PostgreSQL image, source/version IDs and measured HTTP outcomes. [Earlier pre-review success](live-proof-before-final-review.json) remains historical; the final proof includes subsequent SQL/integrity hardening.

The probe created its own PostgreSQL container and private temporary root. A fresh child API process used a per-launch nonce ownership check before any upload, preventing a port collision from directing mutations to another service. It uploaded the existing `docs-website/ENGINEERING.md`, then a replacement with an added HTML comment. Only uploaded bytes changed; the repository document and operator corpus were untouched.

After terminating/recreating the API process and physically restarting the owned database container, exact HTTP downloads still returned both versions:

| Original | SHA256 |
| --- | --- |
| ENGINEERING.md | `353c22e077de67bbf8d35fc104bbdf2cebd0adf126e68d3ade96511c45b93988` |
| Replacement with comment | `f4013b6b3df59943144fa6be729f8515a819e32604b48e3bab8f800ebb83c9b8` |
| Binary fixture | `316a787d774ecfa51f498bc1c468ef54c9ba0ef76adf88939d837abb0343692c` |
| Exact CRLF Mermaid source | `9de4e234e20553e86a0db247c988b4924acc7114869a8cab9723591a734a677c` |

Each synthetic binary/Mermaid fixture has two elements and three representations of one occurrence. The model-description fixture remains explicitly `unverified`; no model was called and no Mermaid grammar was qualified. Final faults returned 404 `WORKSPACE_NOT_FOUND`, 409 `EVIDENCE_VERSION_MISMATCH`, 503 `ASSET_INTEGRITY_ERROR` and 409 `EVIDENCE_INCOMPLETE`, with no original bytes in error responses. The proof removed its own container/volume and temporary root. The main database/API were not restarted or migrated.

Two earlier harness issues were corrected before the successful proof: the default Windows Uvicorn Proactor loop could not operate psycopg, and an ephemeral Docker mapping changed after restart. The probe now uses the existing Selector-loop convention and a fixed reserved loopback port. These were harness failures, not successful application qualification. A later independent review added the child-owner nonce fence; the final proof was rerun afterward.

The Mermaid producer also deliberately commits SQL while its blob remains staged, then exits. The new API process repairs the referenced object; the proof checks that no staged file remains and that the exact Mermaid bytes survive subsequent API/database restart.

## Checks

Final full backend regression: **1786 passed, 4 skipped, zero failures/errors**, 320.16 seconds. Explicit disposable database DSNs and the existing offline Qwen tokenizer were enabled. The four skips are the opt-in Dense/model GPU smokes and two large storage/restart benchmark gates, outside this content foundation.

- `hatch run workbench-api:check`: passed; 209 Python files formatted.
- `hatch run workbench-api:types`: passed; 209 Python files.
- Probe and retention CLI: Ruff and scoped mypy passed; CLI help verified.
- Frontend: typecheck, format check, all **451 tests / 23 files**, production build passed. Existing dependency directive warnings remain nonfatal.
- PostgreSQL focused final matrix: **68 passed**, including populated `0002` upgrade/no-op/checksum, RLS, SQL immutable/trust/identity guards, publication rollback, historical lookup and existing ingestion/index/persistence regressions.
- Content/preparation/ingestion focused matrix: **58 passed**, including fake approved PDF output, malformed handoff rejection before staging, exact bytes, junction refusal, scoped recovery and grace/reference cleanup.
- Initial full backend run: 1734 passed, 20 skipped, 14 setup errors and one failure. Every failure came from the two stale embedding assertions requiring head `0005`. They now use `HEAD_REVISION` while retaining historical setup/checksum/lexical/coverage assertions; the affected **16 tests passed** on rerun. No qualification threshold was relaxed.
- `hatch run workbench-api:python -m scripts.workbench_content_probe`: final PASS, actual HTTP/SQL/blob and API-process/database restart.
- Documentation sidebar JavaScript syntax and scoped Git whitespace checks passed. A complete documentation website build was not run. No browser interaction changes or new GPU/model calls were required.

Database tests use the existing explicit test DSNs only to create UUID-named disposable databases. The final full run additionally sets the existing offline `WORKBENCH_TEST_QWEN_TOKENIZER_DIR`; GPU/large benchmark gates remain opt-in.

## Design and residual limits

Bytes are finalized and verified before SQL publication, an explicitly recorded refinement of the proposed SQL-before-finalization order. This keeps byte-write failures before activation. SQL failure can leave an orphan; there is no distributed atomicity claim. Authorized staged records can be repaired idempotently. Cleanup defaults to dry-run, requires grace and fresh SQL checks, and destructive application requires stopped writers. Referenced originals are retained.

Rollout stays disabled without `WORKBENCH_ASSET_ROOT` and migrated scoped metadata. Existing v1 original flags remain false; historic chunks receive no fabricated originals or automatic backfill. Same-byte replacements retain existing `unchanged` behavior. The local adapter uses operator filesystem permissions/host encryption; it does not implement cloud storage or encryption. Windows has file fsync plus atomic rename but no directory fsync in this adapter. Production authentication, OCR/VLM/Mermaid parsing, semantic evidence checking and an evidence viewer remain successor work.
