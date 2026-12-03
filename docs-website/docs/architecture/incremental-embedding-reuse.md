---
title: Incremental embedding reuse
description: Exact-input vector reuse across source versions, current citations and bounded operator execution.
---

# Incremental embedding reuse

A changed document is parsed and chunked as a complete new source version. The embedding worker sends only missing, compatible model inputs to the provider. Existing [durable embedding storage](durable-embedding-ingestion.md), generation fences and [immutable originals](original-evidence.md) remain the owners; no additional cache or migration is required.

## Exact inputs and current evidence

The reuse key binds workspace, immutable embedding profile, processing-policy digest and SHA-256 of the exact formatted model input. Model/tokenizer revision, dimensions, normalization and instructions participate in that identity. A heading changes the key when heading context is enabled; metadata outside the model input does not require another inference.

The optional pure `ingestion/delta_indexing.py` planner reserves exact multiset matches before matching changed structural positions for diagnostics and qualification. The paged worker uses exact cache keys directly; it does not reconstruct the whole historical source to decide reuse. Duplicate passages retain independent occurrences. A reused vector supplies values only: each new chunk keeps its own source version, character/page/line spans, content evidence and authorization. Matching text never grants permission to reuse another workspace's vector.

`PostgresPersistence` verifies physical vector availability, dimensions, finiteness and normalization before reuse. Missing or invalid vectors are misses. An invalid immutable cache row cannot be overwritten by the worker: repair requires the existing operator boundary, and semantic readiness remains closed. A cache hit is never inferred from a chunk hash or an old mapping alone.

The direct predecessor lookup uses the completed update job's observed previous active version, scoped to one source. Missing observations yield `NO_OBSERVED_PREDECESSOR` for structural comparison; verified compatible same-workspace vectors may still be reused. The lookup does not guess chronology from timestamps or scan the corpus. Incompatible profiles require new inference without attempting to reconstruct unavailable historical instruction text from its hash.

## Publication and recovery

Accepted lexical publication activates the new source version first. A complete semantic generation becomes ready only when all current eligible chunks have valid mappings under the selected profile. During partial work or provider failure, lexical search stays available and Dense is explicitly not ready. Previous semantic generations and originals remain retained; they cannot be served as though they belonged to the new active version.

Leases, source/version checks and transactional cursor advancement reject late or superseded results. Restart resumes committed progress; the new version can reuse vectors already committed before interruption. Source disappearance from one upload is never interpreted as deletion. Rename, metadata/ACL and authorized deletion are explicit source observations, not new destructive operations.

Worker completion does not enable Dense HTTP. The [existing measured Dense composition](live-dense-search.md) and its capability gates remain required. Ordinary API startup remains lexical.

## Scoped work and rollback

After loading the existing PostgreSQL environment and obtaining a fresh [capacity calibration](durable-embedding-ingestion.md#measured-admission-and-operator-commands), restrict scheduling and leasing to one exact source/version:

```powershell
hatch run workbench-api:python -m scripts.workbench_embedding_backfill --capacity-config .cache/workbench-capacity/calibration.json --source-id SOURCE_ID --version-id VERSION_ID --output .cache/workbench-capacity/delta.json
```

Both IDs are required together. The report distinguishes execution scope from workspace-wide coverage: finishing this source cannot advertise a globally ready index if other sources lack vectors. An expired calibration must be renewed; the delta path does not bypass admission or capacity bounds.

Add `--no-vector-reuse` to skip durable cache reads for queued work. This forces provider work for distinct inputs while retaining within-batch deduplication and immutable history. It does not reopen completed jobs, delete vectors or force an unchanged upload into a new version. Full versioned reembedding requires explicit versioned reingestion under the appropriate processing/profile identity.

## Measurement boundaries

Worker statistics expose reused occurrences, distinct generated inputs, duplicate occurrences, baseline/reused/duplicate input tokens, provider duration and usage provenance. Successful provider work is counted even if a later publication fence rejects its result. Logical saved-token counts advance only for committed work.

Provider-port invocations are not GPU kernel or network receipts. Use governor `attempts_sent` for actual dispatched requests, provider-reported usage where available, and explicitly labeled native-tokenizer proxy counts otherwise. Compare measured full-reindex and delta runs separately from initial corpus bootstrap. Drift (`1 - cosine`) is diagnostic only; exact keys determine reuse. Correction-window reports must declare polling, stale counts and censored failures; they establish no answer-generation SLA.

Qualification, fixture/runtime distinctions and local document verification are recorded in [DELTA-001](../../../tasks/TASK-RAG-DELTA-001-incremental-reindexing-and-embedding-vector-reuse.md).
