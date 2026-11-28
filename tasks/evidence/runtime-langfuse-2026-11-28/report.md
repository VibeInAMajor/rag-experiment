# Actual RAG connection to existing Langfuse

**Date:** 2026-11-28 (Europe/Kiev)

**Inspected repository base:** `2fd4c4099abf98e8a38e4e00e4a45049e41d878b`, plus the recorded working-tree changes.

**Outcome:** requested local collector connection is operational. The whole OPS-001 task remains PARTIALLY COMPLETE because broader benchmark/quality/alert gates are distinct from this connection.

## Authorized action and actual destination

The user authorized integrating the existing local Langfuse instance, which already served another application, with a new container only if reuse were impossible. The existing healthy **Langfuse 4.59.0** instance on loopback port 3000 was reused. A separate project and dedicated API key were created through its authenticated administration UI:

- Project: [RAG Workbench](http://127.0.0.1:3000/project/cmx0r7bb20003qu4ycfgqkmuj).
- Project ID: `cmx0r7bb20003qu4ycfgqkmuj`.
- Credential reference: ignored `.local/workbench-observability.json`; no values appear in Git or this report.
- New key/project identity independently verified through the supported projects API: HTTP 200.
- Existing application projects, service containers and their data preserved; no new collector container deployed.

## Real runtime proof

The main API was restarted through this checkout's verified launcher with `-RestartApi`. UI, validator, PostgreSQL and model services were reused. The independent mirror was started with the approved key-file reference and later reused. API readiness remained HTTP 200.

An ordinary Live lexical search against the existing corpus returned HTTP 200 and **3 results**, using `postgres-fts-baseline` / `postgres-fts-baseline-r1`. The final post-restart request reported **141 ms**; this is one observation, not a percentile/SLO claim.

Final trace: [`5c78f11829cd4f63bc25691282fd84ba`](http://127.0.0.1:3000/project/cmx0r7bb20003qu4ycfgqkmuj/traces/5c78f11829cd4f63bc25691282fd84ba). Run ID: `ce09af188d7b4f70b1d7757e2e58c29c`.

The collector's supported Observations v2 API independently returned exactly **7 linked spans**:

| Stage | Observations |
| --- | ---: |
| HTTP request | 1 |
| Search | 1 |
| Haystack pipeline | 1 |
| Lexical retrieval | 1 |
| PostgreSQL transaction | 3 |

All statuses are `ok`; parents resolve within the same trace, and run/profile/index-generation identities agree. Measured timestamps and durations are present. Input/output are absent. No source/query contents, vectors, credentials or raw filenames were found in exported metadata. A prior successful query was also checked visually in the collector tree; a safe screenshot and filtered verification records remain under ignored `.cache/workbench-observability/`. The task-owned browser was closed after verification.

A separate useful real-search process after the receipt fix also observed **7 retained / 7 exported / 0 dropped / 0 export failures**. Its trace is `592d930694bf42f9b28688c03fca7a98`, independently fetched from the collector. An earlier diagnostic process used Windows' incompatible default Proactor loop and observed a dependency 503; that fault was kept distinct from the successful production API, which uses the required Selector loop.

## Real agent mirror and acknowledgement correction

The retained local agent run was checkpoint-only: the collector accepted **1 AGENT root + 46 checkpoint EVENT observations**, with physical requests **0** and no GENERATION. This is evidence of real journal export, not evidence of a newly paid provider call. Canonical local usage/cost accounting was unchanged.

The first actual export exposed an upstream contract discrepancy. Langfuse 4.59.0 returns a BullMQ queue-job receipt for HTTP 200, unlike the documented standard OTLP empty success object. The strict parser therefore froze the already accepted batch instead of blindly replaying it. The pinned [collector handler](https://github.com/langfuse/langfuse/blob/v4.59.0/web/src/server/otel/processOtelIngestion.ts) and [queue publisher](https://github.com/langfuse/langfuse/blob/v4.59.0/packages/shared/src/server/otel/OtelIngestionProcessor.ts) establish the exact compatibility schema.

The adapter now also recognizes only that bounded, typed receipt: expected job/queue names, fresh attempt state, UUID/timestamps, ingestion version, matching public key and project-scoped file reference. Authentication-bearing receipt contents are never logged or saved. Unknown responses, malformed JSON, nonstandard partial success and permanent rejection still quarantine without automatic retry. New positive/negative tests enforce this boundary.

Before repairing the existing frozen cursor, all **47** remote IDs, types, parent links, timestamps and canonical metadata were compared with the exact deterministic local projection. Under the existing file lock, the binding/fingerprint/state were rechecked and only that acknowledged record changed from offset `0` to `47`, `blocked=true` to `false`. No reset, resend or remote write occurred. The remote trace still contains exactly 47 observations. After restart, the mirror reports **zero failures and zero quarantined runs**.

## Implementation and reuse

- `observability/tracing.py`: finite safe stage schema, inherited async context, measured timings, trace-consistent sampling, bounded local retention/queue and background OTLP export. Workers start lazily; unused app construction opens no thread. Export/drop counters disclose coverage.
- `observability/configuration.py`: strict 16 KiB local configuration and optional explicit environment override, regular-file/parent checks, duplicate-member refusal, secret fields and sanitized configuration failures.
- `api/runtime.py` and the listener entry point: approved collector composition with local fallback independent of readiness. Explicit `create_app(settings=...)` stays isolated from collector discovery.
- HTTP boundary, search, existing PostgreSQL transaction, lexical/Dense Haystack owners, ingestion parse/chunk/publication and embedding provider/job/vector owners: app-owned trace stages without enabling content/SDK capture or altering authorization, admission, retrieval scores or publication rules.
- Existing `AgentJournal`, canonical operations projection, `log_event`, `httpx`, filelock and mirrored cursor logic were reused. No new dependency, migration, MAF provider change or frontend flow was introduced.
- `start.ps1`: verified API restart without UI rebuild, independent configured mirror start/reuse/restart, hidden worker windows and unchanged explicit database migration/seed requirements.

## Executed checks

| Check | Actual result |
| --- | --- |
| `hatch run workbench-api:check` | PASS; Ruff/format, 174 files |
| `hatch run workbench-api:types` | PASS; 174 source files |
| Final observability + Agents HTTP + HTTP-boundary suite, excluding only the separately recorded pre-existing import-boundary failure | **143 passed, 1 deselected**, 23.14 s |
| Real disposable PostgreSQL lexical routes and ingestion stability, with explicit test role DSNs loaded locally | **39 passed**, 39.19 s; fixture-owned UUID databases only |
| Receipt/canonical mirror tests | **57 passed** |
| Embedding/provider/Dense regression selections | **96 passed / 2 skipped**, later **72 passed** after job-trace changes; new job-isolation/restart test passed |
| `hatch run workbench-api:test` | **1300 passed, 225 skipped, 3 failed**, 118.05 s |
| `.\start.ps1 -RestartApi`, then ordinary `.\start.ps1` | Main services healthy; verified restart/reuse and independent mirror startup |
| Real collector fetch and UI inspection | Final production trace and prior trace each contain 7 safe coherent successful observations |

The full run collected before the last receipt-specific test additions; the final 143-case selection covers those changes. The three full-suite failures are the same base-reproduced discrepancies documented in the [earlier evidence](../agent-trace-export-2026-11-28/report.md): old `upload_folders` feature expectation, missing explicit HTTP permission for the pre-existing reranker adapter, and stale Markdown parser revision expectation. They were not relaxed or represented as passing.

Local console logs are under `output/` and intentionally ignored. No frontend source changed; frontend/browser-app build gates were not rerun. Disposable SQL verification was executed; the full suite's conditional skips remain explicit. No model/paid requests, new judge evaluation, source relabeling or 100-query benchmark were performed for this connection.

## Remaining limits and rollback

Raw model/provider/profile identifiers remain hashes, and canonical token/cost evidence remains metadata. Native collector billing dashboards are not populated with inferred prices. Active/unterminated agent runs stay local until durably terminal. Runtime telemetry can drop under bounded overload and reports those drops; it is not a durable audit ledger. Agent replay delivery remains at least once across an ambiguous send or acknowledgement/checkpoint crash window.

ANN/hybrid/OCR/visual evidence are unqualified; broader quality cohorts, 100+ label-backed benchmarking, baseline-driven alerts and production-load/retention qualification remain pending in OPS-001. Connecting Langfuse does not itself require or prove these gates.

To disable runtime export, remove only the approved trace configuration and restart the verified API. Stop the independent mirror worker as well; neither action changes corpus/vector/index generations or local accounting. Preserve cursor state for recovery rather than resetting it. The remote collector owner controls telemetry retention/access/deletion; disabling export does not delete already accepted records.
