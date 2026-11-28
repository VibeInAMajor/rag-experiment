# Optional agent trace mirror — implementation evidence

**Date:** 2026-11-28 (Europe/Kiev)

**Inspected base:** `2fd4c4099abf98e8a38e4e00e4a45049e41d878b`

**Verdict:** immediate agent journal slice implemented and offline-verified; collector export DISABLED / NOT TESTED; broader OPS-001 remains PARTIALLY COMPLETE.

## Completed scope

- [x] Reinspected the task, engineering conventions, module map, version 1 journal, accounting projection, DTOs and existing Agents routes.
- [x] Used three collaborating agents for projection/transport, independent tests and security/baseline review.
- [x] Reused existing safe journal production without modifying MAF or paid provider calls.
- [x] Reused canonical accounting/replay normalization as `agents/operations.py:project_run_events`; added a hashed journal namespace in `AgentJournal.source_id`.
- [x] Implemented metadata-only immutable OTLP trace, root agent observation and one generation per canonical physical call in a terminal run.
- [x] Preserved failed-call usage, cache categories, exact decimal cost estimates/kind and unknown values; checkpoint reuse/rejection/replay are not paid generations.
- [x] Implemented independent opt-in polling, bounded sends, single-writer lock, destination/source binding, immutable fingerprint checks and atomic cursor recovery.
- [x] Prevented retries after partial/permanent collector acceptance failures; kept transient transport failures retryable with bounded backoff.
- [x] Added operator documentation, navigation, command registration and release note.

## Changed owners and reuse

| Files | Responsibility |
| --- | --- |
| `apps/workbench/observability/agent_trace_export.py` | Safe projection and explicit Langfuse OTLP/HTTP adapter; existing `httpx` dependency |
| `apps/workbench/observability/agent_trace_worker.py` | Detached poller, checkpoint/quarantine and CLI; existing `log_event`, filelock and strict journal file/JSON helpers |
| `apps/workbench/observability/tests/test_agent_trace_export.py` | 44 synthetic/offline cases with real canonical projection and mocked collector HTTP |
| `apps/workbench/agents/operations.py` | Exposed existing projection and result type; existing local readers use the same implementation |
| `apps/workbench/agents/journal.py` | Hashed source identity; original path/file/schema checks remain authoritative |
| `apps/workbench/api/tests/test_http_contract.py` | Explicit `httpx` permission only for the new transport adapter; no broader import relaxation |
| `pyproject.toml` | `workbench-api:agent-traces` operator command; no added dependencies |
| `apps/workbench/api/README.md`, `docs-website/docs/architecture/rag-observability.md`, `docs-website/PROJECT_MAP.md`, `docs-website/sidebars.js` | Actual readiness, configuration, ownership, recovery and disclosed limitations |
| task, this report, `.gitignore`, release note | Scoped acceptance/evidence and safe report retention |

The donor `maf_langfuse.py` / `maf_diagnostics.py` at the task's pinned source were inspected through the connected GitHub reader. Only journal-first physical identity/lifecycle ideas were reused. Donor full-fidelity content recording was excluded. Fresh official [Langfuse OTLP](https://langfuse.com/integrations/native/opentelemetry), [v4 migration](https://langfuse.com/integrations/native/opentelemetry/migration-to-v4) and [OTLP response](https://opentelemetry.io/docs/specs/otlp/#otlphttp-response) contracts determined the endpoint and retry handling.

## Executed verification

| Command | Actual result |
| --- | --- |
| `hatch --version` | Hatch 1.18.2 |
| `hatch run workbench-api:check` | PASS: Ruff and formatting, 167 files |
| `hatch run workbench-api:types` | PASS: 167 source files |
| `hatch run workbench-api:python -m pytest -q apps/workbench/observability/tests/test_agent_trace_export.py apps/workbench/api/tests/test_agent_routes.py` | Final focused run: **52 passed**, including **44 new export cases**, 5.89 s |
| `hatch run workbench-api:test` | **1250 passed, 225 skipped, 3 failed**, 105.05 s; three failures independently reproduced at the unmodified base |
| `hatch run workbench-api:agent-traces --once` | Exit 0; safe diagnostic `agent_trace_export`, status `disabled`; no destination configured |
| `hatch run release-note optional-agent-trace-export` | Generated the scoped release note, then edited to shipped behavior |
| `node --check docs-website/sidebars.js` | PASS |
| Local Markdown link existence check for the new guide and API README; `git diff --check` | PASS |

The broad run collected before the final duplicate-ACK regression was added; the final focused run covers that last strict-JSON change and all export/API-agent tests. No new full rerun was needed after that focused negative case passed. Local console captures are `backend-tests.log` and `focused-tests.log` beside this report; they are intentionally ignored rather than publishing test diagnostics. Source hashes below identify the final implementation.

Tested cases include semantic and exact replay, paid failures with tokens, unknown/conservative costs, model mismatch normalization, private identifier redaction, complete and partial responses, retryable/permanent HTTP statuses, duplicate JSON acknowledgement members, response/batch bounds, partial-tail completion, cursor restart/corruption/mutation/source/destination binding, concurrent lock contention, and no I/O with disabled/incomplete configuration. A damaged timeline and a quarantined collector batch do not starve another valid run.

## Existing failures, rechecked against the base

A separate clean detached worktree at the inspected base was executed through the same Hatch environment, with its working directory and imported package origin verified. The three exact tests reproduced **3 failed, 0 skipped in 6.02 s**. The temporary checkout/runner were then safely removed; its local result log was preserved. Findings remain **open, pre-existing and outside this slice**:

1. `api/tests/test_database_dependency.py::test_database_readiness_does_not_enable_execution_profiles`: expected feature map lacks the existing `upload_folders: false` field.
2. `api/tests/test_http_contract.py::test_framework_and_provider_imports_stay_inside_explicit_adapters`: existing `reranking/local_reranker.py` imports `httpx` without an adapter permission. The new exporter has its own exact permission, but does not change the reranker owner.
3. `parsing/tests/test_parser_registry.py::test_only_qualified_text_formats_can_select_a_parser[markdown]`: existing `raw-markdown-r3` is tested against an old `-r1` suffix expectation.

No tests were relaxed to manufacture a green full suite. Two problems found within the new slice were fixed: projection timeline failures now quarantine only that run, and partial acceptance/permanent rejection freezes the batch across restarts instead of blindly retrying it.

## Intentional boundaries and unrun gates

- **NOT TESTED:** actual collector delivery/retrieval, real telemetry during useful paid work, production retention/access policy, exporter-load qualification, disposable PostgreSQL integrations, native model inference, frontend build/browser smoke and the documentation-site build. Backend conditional tests retain their 225 skips. UI and database behavior were not changed.
- **PENDING:** cross-stage SQL/model/retrieval/ingestion tracing, 100+ gold retrieval queries, generation-bound RAG metrics, ANN comparison, TPM/GPU metrics and alerts. No broader quality qualification is implied.
- Only durable terminal runs are exported. Unterminated crashed runs, including any completed physical calls inside them, remain local.
- Arbitrary model/provider/profile/ID strings are hashed. Canonical usage and estimated cost stay in metadata, so native Langfuse model/pricing dashboards are not populated. No raw prompts, outputs, source data, hidden reasoning, credentials or arbitrary URLs are exported.
- Delivery is at least once. Ambiguous transport failure or an acknowledgement/cursor crash window can replay stable IDs. Remote deduplication is not guaranteed; local accounting never changes.
- HTTP timeout is inactivity-based, not a strict total deadline. Retry backoff caps at 60 seconds; `Retry-After` is not consumed. The worker remains independent of API/paid execution regardless of collector delay.
- Journal retention bounds replay; expired history is not recovered by an unbounded spool. Stop the worker and clear only its trace configuration to roll back. Investigate preserved checkpoint state before resetting it, because reset can replay remote spans.

## Final source SHA256 (raw working-tree bytes)

| File | SHA256 |
| --- | --- |
| `observability/agent_trace_export.py` | `bda3fb4f63f0de2fde79bf953334e9264442d79e5610d9a37b3b1bfeaca52a4a` |
| `observability/agent_trace_worker.py` | `e08f7ff888e5ea1d8a6b74c6d8b5b649687546fcdc99585e2d9feb2e0be75fcb` |
| `observability/tests/test_agent_trace_export.py` | `5a7839291832e48ebd811d16f65d8a76a8fe0a79ea60a25c6e57b861c4b1ce1e` |
| `agents/journal.py` | `ee38fed2d3a291c9c9c2e1392b3b365afe1c047115703a72304bbca407cd827d` |
| `agents/operations.py` | `35bb3be05f95c3a74c88aa659da7f67be7eb40a685387a062c2e8d3fe313bf74` |

Paths in the hash table are relative to `apps/workbench/`. No model/index/source revisions were changed by this slice.
