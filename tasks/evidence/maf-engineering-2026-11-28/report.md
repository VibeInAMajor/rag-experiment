# MAF-002 engineering completion

**Date:** 2026-11-28 (Europe/Kiev)

**Inspected base:** `5504e5eaa371d19a8c20b8680455ced612fac6c9`; clean tree at task start.

**Delivery:** standalone runtime **0.4.0**, engineering scope COMPLETE under the task's current operator decision. **Provider calls: 0.** No paid calibration, model qualification, pilot replay, dataset relabeling or service deployment was performed.

## Completed checklist

- [x] Rechecked the latest implementation, root/scoped guidance, four-mode judge contract and current operator amendment; used three collaborating agents.
- [x] Preserved the already resolved configured-capability selection behavior and both Sol profiles' shared limits; added a versioned policy marker without inventing a model PASS.
- [x] Implemented authorized scoped reusable prefixes, stable hashed cache identity, exact user-JSON reconstruction and strict actual SDK wire guards.
- [x] Implemented redacted post-serialization measurements, strictly offline token estimation and bounded quota/Retry-After diagnostics.
- [x] Completed versioned ordinary/read/write/output accounting, reasoning subset checks, model-specific tariffs, conservative reserves, signed savings and explicit unknowns.
- [x] Preserved default CLI JSON v1 and old records; added explicit JSON v2 and additive journal/API/TS/OPS-mirror compatibility.
- [x] Extended the existing calibration manifest/summary for reproducible policy fingerprints, coverage, eligible-call hit rates, errors, per-mode counts and estimated savings; no second evaluator.
- [x] Passed standalone, consumer, schema, frontend and build checks; documented limitations and DATASET-002 handoff.

## Current implementation and reused owners

| Owner | Final change / reuse |
| --- | --- |
| `apps/maf/src/agent_runtime/adapters/prompt_cache.py` | Extended the existing static cache policy with explicit authorized `scoped-reference/v1`, exact-offset text splitting, scoped routing/key hashes and a frozen policy descriptor |
| `adapters/maf_openai.py`, new `adapters/input_measurement.py` | Existing one-shot MAF/OpenAI transport; actual SDK roles/content/breakpoints checked before egress, redacted wire-component counts, optional verified local tokenizer, allowlisted quota observations |
| `contracts.py`, `configuration.py`, `runtime.py` | Existing neutral envelope/admission/pricing owners; typed telemetry, explicit v2 serializer, validated cache policy, per-model rates/fingerprints and unchanged reserve/egress/cap checks |
| `cli.py`, `operations.py`, existing journal | Explicit result/cache controls, one terminal stdout JSON, safe optional stderr/journal metadata; original journal retention/sequencing unchanged |
| `calibration/run.py` | Existing controls, source checks and scoring preserved; new manifests pin cache/tariff/result versions and summaries disclose observed coverage |
| Workbench contracts, operations projection, OpenAPI and TS decoder | Additive strict nullable metadata; legacy catalog CAS and historical call identities preserved; no SDK imports across package boundaries |
| Existing OPS trace adapter | Flatten only validated new telemetry fields; no raw headers/source data and no duplicate accounting |
| MAF README, Semantic Judge contract, architecture/map, release note | Operator controls, compatibility, rollback, ownership and actual verification |

Prompt/schema definitions and quote validators under `agents/semantic_judge/`, the frozen control manifest, historical calibration/pilot reports, protected dataset labels and caller checkpoints were not changed. Runtime dependencies remain standalone; the new tokenizer dependency is pinned to `tiktoken==0.14.0` and never downloads assets during invocation.

The donor cache/accounting/measurement patterns were inspected at the task's pinned Enterprise revision, then adapted to these existing owners. No Enterprise runtime, session history, persistent cache server, provider fallback or duplicate evaluation service was imported. Current [OpenAI cache semantics](https://developers.openai.com/api/docs/guides/prompt-caching) and [Standard short-context rates](https://developers.openai.com/api/docs/pricing) were rechecked alongside the installed OpenAI 3.60.0 / MAF adapter 1.18.2 wire behavior.

## Functional cache proof without a provider call

The hash-verified local `o200k_base` asset was copied into a test-only cache directory and consumed by the standalone environment, without downloading data or making a provider request. Native rubric estimates exactly reproduced **317 / 451 / 286 / 345** tokens for reference/evidence/context/answer instructions. The four existing static prefixes are below 1,024; normal static/default framing therefore remains an honest no-breakpoint fallback.

The installed SDK and a mock transport exercised approved authored question/reference data in both Sol profiles. The user blocks concatenate to the exact validated input JSON; source order, text, offsets and hashes stay intact. Unique candidate/context/answer content remains after the last breakpoint. The key changes for scope, prompt/schema, profile/model or reference changes, and stays stable for a changed unique suffix. Developer instructions are not duplicated and supplied data never gains developer authority.

| Mode, for each Sol model | Prefix estimate | Suffix estimate | Serialized body bytes |
| --- | ---: | ---: | ---: |
| `judge_evidence` | 1,356 | 89 | 11,398 |
| `judge_context` | 1,136 | 89 | 10,156 |
| `judge_answer` | 1,195 | 131 | 11,745 |

These are **six SDK mock calls and zero provider calls**, not observed cache hits or billed usage. [Sanitized native SDK-wire record](native-cache-wire.json). `derive_reference` retains its source-first semantics and static fallback. Tiny prefixes, missing assets, unsupported profiles or absent reuse authority fall back explicitly. Negative tests reject role escalation, suffix breakpoints, changed hints/source framing and revoked scope before any network attempt.

## Executed verification

| Command / check | Actual result |
| --- | --- |
| Initial standalone `hatch run test -q` | **141 passed** before edits |
| Final `hatch run check` in `apps/maf` | PASS; Ruff and formatting, 39 files |
| Final `hatch run types` | PASS; strict mypy, 27 source files |
| Final `hatch run test -q` | **242 passed**, 9.81 seconds |
| `hatch run calibrate --check` | `FROZEN_OFFLINE`, 32 requests planned / 29 distinct / 3 repeats; **0 executed provider requests** |
| `hatch build --target wheel` | `rag_maf_agent_runtime-0.4.0-py3-none-any.whl` built |
| Workbench backend `check` / `types` | PASS; 174 source files |
| Agents routes + OPS mirror regression selection | **71 passed**, 7.38 seconds |
| Published OpenAPI parity test | PASS |
| Web `npm run typecheck` | PASS |
| Web `npm run format:check` | PASS |
| Web `npm test -- --run` | **438 passed**, 23 test files |
| Web `npm run build` | PASS |

The frozen control manifest remains `caa72c9408c4ab4a2066671524be825824addebbc5491b94fead1597c4b606cf`. Its semantic thresholds and source controls are unchanged. The new engineering/calibration fingerprint is `2ac45eb9dd3e20792d3d594c74450a780d01ea599d55a16dd6219217d780f889`, with runtime 0.4.0, explicit result schema 2, `usage-accounting/v2` and `explicit-30m/v2`. This is an offline manifest, not a new semantic PASS.

The complete Workbench/Haystack repository suites and a live UI/provider smoke were not run; the changed consumers were checked with their focused backend/decoder tests and all four frontend gates. Local command logs remain ignored under `output/`; test helper scripts and tokenizer assets remain ignored under `.cache/maf-engineering/`.

## Bugs and contract issues resolved

- Cache work was previously limited to static rubrics below the cache threshold. Added explicit safely scoped reference-prefix reuse without padding, hidden state or repeated verdict reuse.
- Old catalog CAS hashes changed when a new optional policy marker defaulted to null. Omit that field only when absent, preserving the exact legacy fingerprint; explicit policy changes still alter it.
- Small negative savings could serialize in scientific notation and fail the consumer's decimal contract. Journal metadata now uses fixed decimal notation without removing valid negative savings.
- Exact savings could otherwise be paired with incomplete canonical usage. Validate coherent accounting states and clear unproven/duplicate journal accounting instead of promoting it to known charges.
- A known ordinary-input counterfactual does not imply known cache cost. Preserve that legitimate partial state while keeping net savings unresolved.
- Missing model identity is missing usage evidence; an actual different model is a model mismatch. Neither invents a known discount or reprices history.

## DATASET-002 handoff and rollback

The existing protected caller was inspected as code only. Its `QualifiedInvocation` already supports explicitly selected result schema 2, extra cache CLI arguments and pinned expected cache metadata; its legacy defaults and historical checkpoints remain untouched. The default CLI result stays v1, so no incompatible metadata is silently emitted to old callers.

For a future authorized workload, its owner must freeze runtime **0.4.0**, result schema **2**, current mode/prompt/schema fingerprints, the selected profile/model/tariff and exact source/input binding. Scoped reuse adds `--cache-layout scoped-reference --cache-scope <opaque-approved-scope> --allow-cache-data-reuse` alongside the existing explicit external-access and public/synthetic classification flags. Scope and permission are caller assertions, never inferred from retrieved text. Keep the USD 0.40 default reserve authority (current worst case USD 0.397056, hard ceiling USD 1.00). Equal Sol limits do not imply inferred equal tariffs; the rates are explicitly registered by model.

Use nullable v2 cache/input/quota/accounting fields and the existing versioned efficiency-summary logic. Keep errors and unknown usage in physical-call denominators. Eligible hit rate, overall coverage, read-token share and known savings have separate observed denominators. Cache writes can produce negative net estimated savings. Reasoning is already included in output. A missing category is not zero; a queue/checkpoint reuse is not a new paid call. Caller-owned pacing, aggregate budgets, resume and attestation remain DATASET-002 responsibilities.

Before emitting new journal fields to an already running old Workbench process, restart that optional API with the updated consumer and refresh its catalog through its existing setup. No running service or catalog was changed during this engineering task. This is a compatibility deployment step, not a model test.

Disable computation caching with `--cache-layout disabled`; keep/default result version 1 for an unmodified consumer. The no-breakpoint rollback preserves one fresh inference and zero retries. Do not overwrite frozen results or reinterpret cached computation as cached verdicts.

**Not observed:** real provider cache reads/writes, hit rate, latency benefit and net savings for this revision. Actual semantic judgments and cache effectiveness belong to useful authorized DATASET-002 work; no additional 32/64-case or 46-call paid replay is required to complete MAF-002 engineering.
