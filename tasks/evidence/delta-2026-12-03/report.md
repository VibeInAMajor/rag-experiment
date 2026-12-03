# TASK-RAG-DELTA-001 runtime evidence

Date: 2026-12-03. Recipient base: `c7b96d3c527e7d9c534acd32f488df24edc5f080`, branch `ui`.

**PASS:** the final isolated matrix and the guarded existing-document update both completed. Canonical evidence: [isolated runtime](isolated-runtime.json), [main live proof](main-live-proof.json), [browser verification](browser.json).

The recipient reuses the existing EMBED-002 immutable workspace/profile/processing/input cache, current-occurrence mappings, source publication, leases and complete semantic-generation gate. Migration head remains `0006`. Donor commit `955fd049949d3fc462d555be14774e4b255aa15c` informed independently authored scenarios; no donor implementation was copied.

## Measurement boundaries

- Provider: the pinned local Qwen3-Embedding-4B TEI deployment, with the freshly measured production capacity envelope and its exclusive governor. No external paid API or admission bypass.
- API invocations, actual governor attempts, validated provider-reported input tokens, provider-operation duration and observed worker wall time are distinct measurements. Avoided native-tokenizer workload is an exact-input occurrence proxy. GPU kernel time avoided was not measured.
- Markdown and Python use the real recipient parsers and chunkers. The 100-block PDF/table scenario uses an explicitly fake approved PDF DTO through the real PDF chunker and content contracts; it does not qualify PDF extraction, OCR or visual inference. Its text embeddings use actual TEI. The full backend suite separately exercised real Docling on CPU.
- Recall labels are frozen agent-authored synthetic record labels, not an independent quality dataset. No answer generation or SLA was tested.
- Correction time begins when the client observes the completed synchronous upload response, after lexical publication. Client request timestamps and actual server job clocks are included; server acceptance time is not inferred.
- SQL timeout limits remain 3000 ms. Unavailable SQL reads are recorded as unavailable/timeout observations, never as semantic NOT_READY or correct results.
- Evidence contains hashes, opaque IDs, numeric measurements and safe status/error classes. Raw model inputs, source bytes, vectors, credentials and DSNs are excluded.

## Main baseline, measured separately

Before mutation, the existing 49-source corpus had 710 active chunks, only 34 ready embeddings and no complete semantic checkpoint. The authorized baseline backfill generated the missing **676 inputs**, consuming **201388 provider-reported tokens** in **100 successful governor attempts**. It completed 36 jobs with no failed jobs and qualified **710/710** current embeddings at generation **127**. This cold work is bootstrap, not incremental savings. See [initial readiness](main-readiness-before-any-write.json) and [baseline backfill](main-baseline-backfill.json).

The selected retained ENGINEERING source is `665c6c51e7704db5ad71675fa0a31efb`, version `851d20670141408991ff2a0a2a04670e`, SHA256 `4600973ca1299d1f6d1a91a1f9fbafd51cd0f910f2144408ddd4770bb50c01b1`. The current workspace file has different bytes and is not substituted. A read-only native-counter preflight of one indexed comment in the first existing bash fence predicts **15 chunks, 14 reusable exact inputs, one miss**. See [preflight](main-edit-preflight.json).

## Final isolated qualification

Final recipient script SHA256: `8b5d54c1a452a21fad46d47603a9743f01e63d8d486779e8f45d5e4fdc8507e9`. Both canonical runtime reports contain the complete matching recipient-code hash manifest. Final measured profile fingerprint: `5e3513dc019d264f3009f81febe768b0121d65a3eb9c26c3d304bc7550318354`.

| One-edit fixture | Current chunks | Reused occurrences | Generated inputs | Actual document input tokens | Avoided native-token workload |
| --- | ---: | ---: | ---: | ---: | ---: |
| Markdown | 100 | 99 | 1 | 56 | 5464 |
| Python AST/comment | 100 | 99 | 1 | 956 | 93356 |
| PDF DTO/table cell | 100 | 99 | 1 | 22 | 1980 |

Each delta issued one validated document request. Current source/version hashes and independent original/projection/page/table citations were checked. The PDF table cell changed from 12 to 72; no binary PDF byte offsets were invented.

The exact duplicate-add version has **101 independent occurrences, 100 distinct formatted input keys, 101 reused vectors and zero generated inputs/provider requests**. Removing the duplicate reuses all 100 remaining occurrences with zero generated inputs. Duplicated occurrences retain distinct chunk IDs and nonoverlapping source spans.

Model digest, tokenizer digest, query instruction and private-prefix controls each found **zero compatible vectors** through the actual scoped SQL lookup. These are formatter/cache-boundary negative controls, not requests that dispatch a physically different model. Tenant B had zero existing cache hits and generated all 100 inputs for the exact edited definition.

The paired cold comparison includes every reused and rebuilt input of the **edited** version, including the changed chunk. All 100 formatted input hashes match; maximum observed `1 - cosine` versus the independently generated cold vectors is **0.00000564982**. Cold full work observed **5520 provider tokens, 13 requests, 6.846 s provider-operation duration and 8.047 s worker wall time**; delta work observed **56 tokens, one request, 0.641 s provider-operation duration and 2.015 s worker wall time**. These are paired observations, not GPU kernel savings or a general latency guarantee.

Frozen synthetic Recall@5 is **1.0 before and after the factual edit**. The separately declared paraphrase control changes one model input, reuses 99 vectors and yields **2/3 Recall@5**: a recorded quality limitation of this model/query fixture. Its changed-vector drift is 0.0670558, versus 0.00198222 for the factual edit. Drift remains diagnostic; it does not authorize fuzzy reuse or automatic reindex thresholds.

The factual-edit target first appeared correctly at **2.484 s**, then sustained three correct polls by **2.937 s** after the completed upload response. Ten earlier polls were explicitly NOT_READY; stale results, SQL timeouts and unavailable reads were zero. During actual owned PostgreSQL/API restart, only eight of the restart source's 100 mappings were committed and global coverage was **308/400**, explicitly not ready. Recovery reached **400/400**, generation **10**, and retained old/new originals still downloaded byte-for-byte. The report verifies the changed PostgreSQL postmaster clock. Only the isolated owned processes/container were restarted and removed; the shared database and model services were preserved.

## Existing-document update and new index availability

The single guarded comment update created version **`902c4317a5d343d7b0b7a8a56be6ff47`**, SHA256 **`d6e790c9a6a281d7264345adc20260f145abf5141e0b3cb6ba77965fa7b7e718`**. The exact retained original, BOM/line endings and every other byte remain recoverable; both old and new HTTP downloads passed SHA/byte checks.

Actual execution matched the prior plan: **15 current chunks, 14 reused vectors, one generated document input, one successful document request and 83 provider-reported tokens**. Avoided native-token workload was **3028 tokens**. Document worker wall time was **0.734 s**; provider-operation duration was **0.453 s**. The separate semantic search diagnostic used one 29-token query request, so total admission receipts are **two successful requests / 112 provider tokens**; that query is not counted as indexing work.

The complete current internal semantic generation advanced **127 → 128**, with **710/710 eligible active chunks ready**. All **48 other active source versions** remain unchanged, with 49 sources total. The 15 historical mappings reported as stale by storage coverage remain retained history; actual active search returned zero stale-version results.

The ordinary lexical HTTP search returned the new source/version at **rank 1**. The frozen internal exact-vector diagnostic also observed the changed chunk at rank 1; its predeclared main gate required full current-generation availability, with rank diagnostic. First ready observation was **1.063 s**, sustained by **1.531 s**, with four prior NOT_READY polls, zero stale results and zero unavailable/timeout reads. The ordinary API remains **lexical**; this proof does not activate or claim Dense HTTP availability. Root's browser evidence separately checks visible version history and downloads.

## Reproduction

Run code through Hatch. The `main-update` mode also requires the configured application database environment, exact source/version/hash guards and a completed isolated proof whose recipient code hashes still match.

```powershell
hatch run workbench-api:python -m scripts.workbench_delta_probe --mode fixtures --output tasks/evidence/delta-2026-12-03/fixture-shape.json
hatch run workbench-api:python -m scripts.workbench_delta_probe --mode isolated --run --capacity-config .cache/workbench-capacity/delta-calibration-2026-12-03.json --output tasks/evidence/delta-2026-12-03/isolated-runtime.json

. ./apps/workbench/postgres/use-dev-env.ps1
hatch run workbench-api:python -m scripts.workbench_delta_probe --mode main-preflight --source-id 665c6c51e7704db5ad71675fa0a31efb --expected-version-id 851d20670141408991ff2a0a2a04670e --expected-source-sha256 4600973ca1299d1f6d1a91a1f9fbafd51cd0f910f2144408ddd4770bb50c01b1 --output tasks/evidence/delta-2026-12-03/main-edit-preflight.json
hatch run workbench-api:python -m scripts.workbench_delta_probe --mode main-update --run --capacity-config .cache/workbench-capacity/delta-calibration-2026-12-03.json --source-id 665c6c51e7704db5ad71675fa0a31efb --expected-version-id 851d20670141408991ff2a0a2a04670e --expected-source-sha256 4600973ca1299d1f6d1a91a1f9fbafd51cd0f910f2144408ddd4770bb50c01b1 --isolated-proof tasks/evidence/delta-2026-12-03/isolated-runtime.json --output tasks/evidence/delta-2026-12-03/main-live-proof.json

hatch run workbench-api:python -m pytest -q scripts/tests/test_workbench_delta_probe.py apps/workbench/embedding/tests/test_delta_probe_stages.py
hatch run workbench-api:python -m ruff check scripts/workbench_delta_probe.py scripts/tests/test_workbench_delta_probe.py apps/workbench/embedding/tests/test_delta_probe_stages.py
hatch run workbench-api:python -m ruff format --check scripts/workbench_delta_probe.py scripts/tests/test_workbench_delta_probe.py apps/workbench/embedding/tests/test_delta_probe_stages.py
hatch run workbench-api:python -m mypy --explicit-package-bases --follow-imports=silent scripts/workbench_delta_probe.py scripts/tests/test_workbench_delta_probe.py apps/workbench/embedding/tests/test_delta_probe_stages.py
```

These guards deliberately reject replays after the demonstrated version has changed. A new demonstration needs independently selected current immutable evidence and explicit operator scope.

## Regression and discovered issues

[Backend regression](backend-summary.json): 1845 passed, four explicit opt-in skips. After the final SQL change, 49 relevant database/Dense-route regressions passed; the final planner supplement passed 23 tests. Ruff and mypy passed. The broad suite predates the final SQL optimization; the 49-test supplement covers that change.

Final harness regression: **15 passed in 30.80 s**, including the nonempty private-prefix/suffix/heading plan and exact-duplicate key/span tests. Ruff, format checks and mypy passed for all three harness/test files. The ordinary test environment lacks optional PostgreSQL packages; these integration-harness tests run in the existing `workbench-api` Hatch environment.

[SQL performance evidence](query-performance.json) records a real fresh-RLS planner regression discovered by qualification: correlated physical validation repeated dense norm checks and exceeded the unchanged 3000 ms statement limit. Bounded unique-key point lookups preserve every physical/profile/hash/norm check and measured 1.755–2.322 ms canonical execution on the reproduced 100-vector shape. No timeout or readiness gate was relaxed.

Earlier attempts remain diagnostic FAIL records, not acceptance evidence. Attempts 2–3 encountered that SQL timeout. Attempt 4 exposed a harness NativeModelGuard constructor missing its required local asset directory. Attempt 5 passed the complete matrix, then the harness was strengthened to pass actual private-affix settings into its diagnostic plan and to make duplicate fixture whitespace exactly identical. The prior duplicate-add 99-reuse/two-miss observation was legitimate whitespace-sensitive input behavior, not a cache bug.

## Changed owners and reused logic

| Changed files | Purpose and existing logic reused |
| --- | --- |
| [delta_indexing.py](../../../apps/workbench/ingestion/delta_indexing.py), [planner tests](../../../apps/workbench/ingestion/tests/test_delta_indexing.py) | Pure source observations and bounded exact-first occurrence matching; reuse existing candidate records, exact formatter and parser/chunker metadata |
| [embedding_ingestion.py](../../../apps/workbench/embedding/embedding_ingestion.py), [embedding_jobs.py](../../../apps/workbench/embedding/embedding_jobs.py) | Extend the existing leased worker with source/version selection, typed accounting and cache-read rollback; retain existing model request preparation and transactional fences |
| [postgres_embeddings.py](../../../apps/workbench/postgres/postgres_embeddings.py) | Reuse migration 0005's tenant/profile/processing/input PK/FKs, immutable vectors, mappings and semantic generations; add direct observed predecessor lookup and bounded physical validation |
| [worker tests](../../../apps/workbench/embedding/tests/test_embedding_ingestion.py), [worker database tests](../../../apps/workbench/embedding/tests/test_embedding_worker_database.py), [delta persistence tests](../../../apps/workbench/embedding/tests/test_delta_persistence.py), [CLI tests](../../../apps/workbench/embedding/tests/test_embedding_backfill.py), [stage tests](../../../apps/workbench/embedding/tests/test_delta_probe_stages.py) | Positive/negative/restart/race/physical availability, accounting, source isolation and diagnostic configuration coverage |
| [backfill CLI](../../../scripts/workbench_embedding_backfill.py), [qualification CLI](../../../scripts/workbench_delta_probe.py), [guard tests](../../../scripts/tests/test_workbench_delta_probe.py) | Reuse measured capacity/runtime admission, existing upload/content/original services and independently owned disposable infrastructure; actual guarded local proof |
| [operator guide](../../../docs-website/docs/architecture/incremental-embedding-reuse.md), project map, durable-ingestion guide, sidebar, task and release note | Document exact reuse, authority/publication decisions, recovery and measured limitations; `.gitignore` permits only selected safe evidence and excludes transient regression output |

Additional corrected implementation edges: incompatible fallback no longer reconstructs unavailable historical affixes; simultaneous ACL plus content/profile changes cannot be misclassified as metadata-only; actual Python `symbols` metadata anchors retain a later changed method after insertion/line shifts. Physical collision validation uses existing immutable/FK protection without requesting UPDATE privileges on vector rows. Independent reviews checked final tenant/source/profile joins, SQL parameter order and NULL/fail-closed behavior.

Intentional contract decisions are recorded in the task before closure: structural plans remain optional diagnostics beside the paged exact-key execution owner; accepted lexical publication remains immediate; incomplete semantic coverage remains explicitly unavailable while previous immutable data is retained. No additional migration, search wire schema, source store, deletion/ACL-write authority or automatic Dense capability is added.

## Browser result and remaining limits

[Actual browser proof](browser.json) reused the existing version-history smoke against the ordinary local UI/API. Current `902c4317a5d343d7b0b7a8a56be6ff47` and previous `851d20670141408991ff2a0a2a04670e` both downloaded with matching SHA256. Independently removing the single inserted comment from the downloaded current file reproduced every previous byte. Indexed text showed the comment; desktop/mobile checks found no horizontal overflow, page errors, mutation requests or registry changes. The [version panel screenshot](document-versions.png) shows the current and retained earlier originals.

No frontend source changed, so frontend compilation/unit checks were not repeated; the live browser path was checked. Core Haystack's full suite and the complete docs-site build were not run: this change is Workbench-scoped, and docs-site dependencies are absent. The new operator page's five local links were validated. Four explicit backend opt-in skips are listed individually in the backend summary; actual model and server-restart coverage comes from the separate qualified harness.

Remaining limits: the paraphrase control's Recall@5 is 2/3; the PDF delta runtime uses an explicit DTO producer rather than a new extraction qualification; ordinary HTTP remains lexical. Fresh measured capacity is still required for future model work. Invalid immutable physical cache values require explicit operator recovery and cannot be silently replaced by the app worker. Neither cache-read rollback nor source diagnostics delete original evidence or reopen already completed jobs.
