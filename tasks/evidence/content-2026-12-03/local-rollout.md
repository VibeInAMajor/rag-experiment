# Local original-evidence rollout — 2026-12-03

The operator explicitly authorized deployment to the existing local RAG. The database was at compatible revision 0005. A custom-format pg_dump backup was saved before the explicit upgrade to 0006:

`C:\Users\dufra\AppData\Local\RagWorkbench\backups\before-content-0006-20261203-190003.dump`

Migration status after upgrade: revision/expected_revision 0006, compatible true, pgvector 0.8.2. No seed or database reset was run. Existing migration/publisher/API owners were reused.

Original storage is `C:\Users\dufra\AppData\Local\RagWorkbench\originals`. The setting is persisted in the existing ignored PostgreSQL `.env`; its allowlisted loader now includes `WORKBENCH_ASSET_ROOT`. `start.ps1 -RestartApi` started the local application, then a second invocation restarted the main API to prove persistence. API readiness passed, and both port 8011 and the actual UI proxy on 4173 advertise `features.original_evidence=true`.

The existing repository document `docs-website/ENGINEERING.md` was uploaded to the live corpus as a dedicated source, then replaced through the same upload route with a copy containing one added HTML comment. The repository file was not edited. Both exact downloads were compared byte-for-byte and SHA256-checked before and after the main API restart:

| Version | Bytes | SHA256 |
| --- | --- | --- |
| Original | 15790 | `353c22e077de67bbf8d35fc104bbdf2cebd0adf126e68d3ade96511c45b93988` |
| Replacement | 15859 | `4600973ca1299d1f6d1a91a1f9fbafd51cd0f910f2144408ddd4770bb50c01b1` |

[Machine observations and exact source/version/evidence IDs](local-rollout.json) record PASS after restart. All 48 pre-existing sources kept their active versions during the document check; the corpus now contains 49 sources. The verification document and both original assets are retained for inspection.

Launcher tests: 27 passed, zero failures/skips. The first test invocation used an unsupported Pester option; rerunning with the installed Pester 3.4 interface passed. The launcher also built the frontend successfully on initial startup. Full backend/frontend suites were not rerun for this deployment-only loader change; the prior implementation qualification remains separate.

No new application defect was found. Historical documents do not acquire fabricated originals through migration; new uploads retain exact bytes when this root is configured. The existing local-development authorization and operator backup/retention responsibilities remain unchanged. Rollback disables the root setting and restarts the API while preserving schema and originals.
