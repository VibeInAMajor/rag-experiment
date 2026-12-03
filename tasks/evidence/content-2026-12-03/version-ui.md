# Document version UI — 2026-12-03

Implemented on `ui` after local-rollout base `547b348`. The user requested visible current/previous document versions and downloads of each original. This record extends the completed content foundation without replacing its earlier qualification.

- [x] Live Documents now has a Versions tab with newest-first published history, Current/Previous badges, dates, version IDs, original sizes, refresh/retry and bounded older-version pagination.
- [x] Each retained original downloads through its exact source/version route. The browser checks HTTP status, media type, ETag, byte bounds/length and computed SHA256 before saving a Blob. The filename comes from the exact version, including RFC5987 Unicode handling.
- [x] Legacy missing originals are shown as Original unavailable, with no fabricated download button. History metadata works without a byte store; staged/failed versions are not published history.
- [x] Scope/generation/abort handling prevents stale list/download completion after source, active-version, workspace or view changes. Object URLs are revoked after use/unmount.
- [x] Scoped keyset history and exact root-original selection reuse existing PostgreSQL/RLS, content models, AssetStorePort, integrity checks and safe HTTP/Range handling. No migration, backfill, search-scoring change or Preview data was added.

Changed owners: `web/src/views/DocumentVersions.tsx`, its tests and LiveDocumentsContent/styles; shared client/contracts/decoder and transport tests; content HTTP/service and persistence models/PostgreSQL adapter plus scoped tests; OpenAPI, documentation, release note and browser harness. Existing Documents styles, timestamp/error presentation and validated request/cancellation transport were reused.

## Verification

Final relevant backend matrix: **66 passed, zero skips**, 35.70 seconds, using fixture-owned disposable databases. It includes HTTP/OpenAPI parity, existing content/immutability regressions, foreign scopes, exact root selection/derived-asset refusal, version filenames, equal-timestamp pagination and populated-schema history without invented originals.

Full frontend: **463 passed / 25 files**, typecheck and format check passed. Production build passed with the existing nonfatal dependency directive warnings. Ruff/format and mypy passed for all **210** Workbench Python files. The full upstream/Workbench backend suite and documentation website build were not rerun for this additive read/UI change.

The normal launcher rebuilt the frontend and restarted the owned API/UI workers. A real Playwright browser used the actual localhost4173 proxy and existing `ENGINEERING.md` source `665c6c51e7704db5ad71675fa0a31efb`. It selected Versions, downloaded both versions using the visible buttons, verified current/previous badges, and exercised the legacy `demo-backup` unavailable state. Desktop1440 and mobile390 layouts were inspected; there was no horizontal overflow or uncaught page error. No mutation requests were sent and the full49-source active-version registry remained unchanged.

[Browser observations](version-ui-browser.json) include independently checked hashes of downloaded files:

| Version | SHA256 |
| --- | --- |
| Current `851d20670141408991ff2a0a2a04670e` | `4600973ca1299d1f6d1a91a1f9fbafd51cd0f910f2144408ddd4770bb50c01b1` |
| Previous `07eca6466dca4cddb48716bc923f440a` | `353c22e077de67bbf8d35fc104bbdf2cebd0adf126e68d3ade96511c45b93988` |

![Live version history](version-ui-panel.png)

The browser harness is `apps/workbench/web/scripts/document-versions-smoke.js`; its wrapper supplies the existing source and expected two-version identities through `window.__workbenchVersionsInput`. Local generated downloads/screenshots remain under the dedicated ignored Playwright output directory.

Independent review found no remaining actionable issues. A filename-parser mismatch with the actual RFC5987 header was corrected and covered by a Unicode filename test. A new test-only missing list annotation was corrected before final mypy. Original availability remains a point-in-time check: externally missing/corrupted files fail closed at download time. Existing local-development authorization remains unchanged.
