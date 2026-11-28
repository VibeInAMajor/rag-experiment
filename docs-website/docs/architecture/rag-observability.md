# RAG observability: runtime traces and agent journal mirror

The current OPS-001 implementation records measured HTTP, search, Haystack, SQL, parsing/chunking/publication and qualified embedding/vector stages through an app-owned tracing port, and mirrors completed agent journal runs. An asynchronous bounded recorder isolates request execution from the collector. Quality benchmarks, ANN/hybrid/OCR qualification and baseline-driven operational alerts remain separate unfinished gates in the [task](../../../tasks/TASK-RAG-OPS-001-tracing-evaluation-and-search-quality-gates.md).

The user-authorized local connection uses a separate [RAG Workbench project](http://127.0.0.1:3000/project/cmx0r7bb20003qu4ycfgqkmuj) on the existing Langfuse instance. Its dedicated credentials are in ignored `.local/workbench-observability.json`, never in this document or Git. The other application's project and containers are preserved. Run `.\start.ps1 -RestartApi` to apply runtime configuration changes; subsequent ordinary launches reuse existing services and start/reuse the independent mirror.

## Runtime tracing

`observability/tracing.py` owns finite `StageEvent` metadata and `trace_scope` / `trace_stage`. Context variables preserve parent/run/job/workspace identities through async tasks; SQL keeps its original server-derived workspace/RLS context. Existing content tracing and SDK exporters remain disabled. The actual runtime factory `api/runtime.py` loads approved optional collector settings, while constructor-style `create_app(settings=...)` never discovers local collector credentials implicitly.

Each application owns a recorder with a default 256-record queue, 2,048-record local window and one-hour retention. Sampling is trace-consistent (default 100%). Submission never waits for queue space or the collector. Saturation increments drop counters; exporter errors retain local records and increment failure counters. Shutdown waits a bounded interval. Direct background embedding jobs get distinct stable job traces and retain them across pages/retries; no shared constant trace joins unrelated work.

Runtime telemetry uses measured stage durations, finite status/error codes, hashes of private identities and explicit token provenance. Reserved tokens and tokenizer-counted proxies never become provider-reported actual usage. Unsupported ANN/hybrid/OCR/visual stages receive no fabricated observations. A local recorder is useful with export disabled; no collector is a readiness dependency.

## Ownership and execution

MAF and evaluation callers remain the journal producers. Workbench reads version 1 records through `agents/journal.py` and reuses `agents/operations.py:project_run_events` for accounting validation and replay suppression. The exporter imports no MAF runtime and never invokes a provider. `observability/agent_trace_export.py` owns the safe projection and HTTP adapter; `agent_trace_worker.py` owns polling and progress. Existing API `log_event` remains the operational diagnostic sink.

Run the optional process from the repository root:

```powershell
hatch run workbench-api:agent-traces --once
```

Without an explicit `WORKBENCH_AGENT_TRACE_URL` or `WORKBENCH_OBSERVABILITY_CONFIG`, this standalone command reports disabled. The launcher supplies the approved local file to its independent mirror worker. For a manual run, set `WORKBENCH_OBSERVABILITY_CONFIG` to that file's absolute path and `WORKBENCH_AGENT_OPERATIONS_DIR` to the existing absolute journal directory. Alternatively configure the complete explicit URL / `LANGFUSE_PUBLIC_KEY` / `LANGFUSE_SECRET_KEY` environment triplet. HTTPS is required except for loopback HTTP; origin-only URLs forbid credentials, paths, queries and fragments. Credentials are not shipped in Git.

The worker sends [Langfuse OTLP/HTTP JSON](https://langfuse.com/integrations/native/opentelemetry) to `/api/public/otel/v1/traces`, with Basic authentication and `x-langfuse-ingestion-version: 4`. Redirects and environment proxy discovery are disabled. No SDK hooks or automatic provider spans are installed. This deliberately uses a separate metadata adapter instead of automatic instrumentation that could capture content. [Langfuse v4 migration semantics](https://langfuse.com/integrations/native/opentelemetry/migration-to-v4) require complete spans, so the process exports only journal runs ending with `run_finished`.

Omitting `--once` polls every five seconds; `--interval-seconds` accepts 1–60. Stop the mirror worker to disable journal export. To disable runtime export, remove only the approved collector configuration and restart the API. No database or model restart is required. The standalone mirror and runtime background worker are isolation boundaries: even a slow collector cannot hold a query, paid call, journal append or UI request.

## Safe trace and accounting contract

Each terminal run has one deterministic trace and root `agent` span. Each canonical `call_completed` with `requests=1` and no replay flag has one deterministic `generation`. Failed physical calls retain their observed usage and safe error metadata. Reused checkpoints, repeated call events, pre-egress refusals and unknown-egress attempts never become additional provider generations. Non-call records remain finite named events.

Only enum values, measured counts, timestamps, exact decimal estimates and hashed identifiers cross the adapter. Raw prompts, outputs, hidden reasoning, source contents, paths, URLs, tariff documents and credentials are excluded. All arbitrary identifier strings, including model/provider/profile/revision names, are hashed. A hash supports correlation, not anonymization of a low-entropy identifier; collector access still requires operator governance.

Usage categories, cache layout, elapsed time, estimate amount/kind, usage/cost coverage and safe diagnostics come from the canonical operations projection. Unknown values remain absent. Costs stay under metadata; no collector price calculation substitutes for local canonical estimates. Native Langfuse model and billing dashboards are consequently not populated. Model comparisons use hashes and local Agents history. There are no default raw input/output attributes.

The root duration follows the queued and durable terminal timestamps. Physical call duration uses the measured `elapsed_ms`, deriving its start from the completion timestamp; when absent, a zero-duration span explicitly has `duration_known=false`. This does not invent an exact start observation. Active and unterminated crashed runs stay local, including their completed physical calls. Heartbeat-derived local interruption is not a durable terminal event. The mirror reports no result quality or RAG stage measurements.

## Bounded progress and recovery

The journal owner bounds scans to 256 files, runs to 8 MiB and records to 16 KiB, and reads only a committed contiguous prefix. The caller normally retains 100 terminal runs for 30 days. The worker does not modify journal data or its retention. It exports at most one batch per terminal run per poll; a batch defaults to 64 spans and the adapter refuses more than 256 spans or 1 MiB. There is no application-side telemetry queue: the retained journal is the bounded replay source. This slice has no full exporter-load or production latency qualification.

The cursor `.agent-trace-cursor.json` sits beside the journal's `runs/` directory, with a 128 KiB/256-run bound. It contains only hashes, a schema version, span offsets and quarantine flags. A source-directory hash and destination origin/project-key hash bind progress to one journal and collector project. A complete span fingerprint detects changed history. A separate local file lock serializes cursor writers. Each accepted batch is followed by a flushed atomic cursor replacement; unaccepted or partially rejected batches never advance progress.

The [OTLP response contract](https://opentelemetry.io/docs/specs/otlp/#otlphttp-response) forbids retrying partial acceptance and permanent rejection. Those responses, invalid acknowledgements and rejected local batch bounds persist a quarantine flag at the unchanged offset. Later polls and process restarts do not resend that batch. Other healthy runs can progress. A safe error code and run hash identify collector quarantines locally; inspect the cause before deliberately resetting progress. Transient HTTP 429/502/503/504 and transport failures remain retryable; continuous polling uses exponential backoff with jitter, capped at 60 seconds. Collector `Retry-After` is not currently consumed.

Transport is **at least once**. A crash after collector acknowledgement but before cursor replacement, or an ambiguous network failure, can resend stable trace/span IDs. Remote duplicate suppression is not guaranteed. Canonical local accounting never changes, and replayed local call records do not create new generation IDs. A five-second HTTP timeout applies to connection/read/write/pool inactivity, not a strict whole-request deadline. Collector response bodies are bounded to 16 KiB.

Operator actions:

- `failed_runs`: check the configured collector, credentials and cursor accessibility. Fix the cause and rerun; a failed send preserves the previous offset. Diagnostics never include response bodies or raw exceptions.
- `quarantined_runs`: inspect the local journal and checkpoint using their owning tools. Malformed, contradictory or modified history is excluded while other valid runs can progress. A partial/permanent collector rejection or invalid acknowledgement also freezes the batch until operator investigation. Do not edit history to manufacture a successful export.
- `deferred_runs`: active runs await a durable terminal event; a competing worker lock also defers polling. The local UI remains available.
- Destination/source mismatch or a corrupt cursor fails closed for export. Stop the worker, preserve the cursor for investigation, then deliberately use a fresh cursor for a newly approved destination. Resetting progress replays retained runs and can duplicate remote spans.
- Journal rotation can remove runs before delivery. There is no separate unbounded spool or promise to recover expired history. Cursor entries for missing files are pruned when progress is next committed.

The worker rechecks retained history on each poll to detect modifications. Large retained runs can consume CPU; this detached process has not been load-qualified. The collector operator owns remote retention, access and deletion. Stopping the mirror does not delete previously exported telemetry. Ordinary rollback stops the process and clears only its environment configuration; all journal/accounting/API behavior remains available.

## Verification status

Offline tests cover canonical replay, usage/cost unknowns, paid failures, redaction, bounded sampling/retention, concurrent contexts, cancellation, slow/unavailable collectors, strict local configuration, batches and cursor recovery. Actual local Live lexical search has been sent to the new project and fetched through the collector's supported API: one trace contains seven linked successful stages, with no raw input/output. Real disposable PostgreSQL search/ingestion regression checks also pass. No new paid model requests or 100-query benchmark were run. This connection does not qualify production load or RAG quality. Historical [offline-slice evidence](../../../tasks/evidence/agent-trace-export-2026-11-28/report.md) remains separate from the [actual connection evidence](../../../tasks/evidence/runtime-langfuse-2026-11-28/report.md).
