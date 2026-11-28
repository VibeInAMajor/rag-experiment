# Standalone MAF agent runtime

`apps/maf` is an independent Hatch application that runs registered Python agents through Microsoft Agent Framework and OpenAI Responses. It ships a synthetic smoke agent and a Semantic Judge with four typed modes. The judge evaluates only text supplied by the caller. [Semantic Judge contract and calibration](SEMANTIC_JUDGE.md)

## Setup and offline checks

Run from `apps/maf/` or the root of its standalone copy.

```sh
hatch --version
hatch run check
hatch run test
hatch run types
```

Hatch creates a Python 3.12 environment. The first setup may need package-index access. The application and tests do not need OpenAI credentials to start, and tests use local fakes for provider calls. [Dependency manifest](pyproject.toml)

| Runtime dependency | Version | License |
| --- | --- | --- |
| `agent-framework-core` | [1.26.0](https://pypi.org/project/agent-framework-core/1.26.0/) | MIT |
| `agent-framework-openai` | [1.18.2](https://pypi.org/project/agent-framework-openai/1.18.2/) | MIT |
| `openai` | [3.60.0](https://pypi.org/project/openai/3.60.0/) | Apache-2.0 |
| `httpx2` | [2.16.2](https://pypi.org/project/httpx2/2.16.2/) | BSD-3-Clause |
| `pydantic` | [2.14.4](https://pypi.org/project/pydantic/2.14.4/) | MIT |

## Run the live smoke

Provision `OPENAI_API_KEY` in the launching process's environment. The app reads it only for an invocation that passes local admission. `apps/maf/.env` is ignored by Git. A local launcher can export the key from that file into its own process. [Environment variable example](.env.example)

```sh
hatch run smoke --allow-external
```

This submits the built-in synthetic input `The synthetic marker is cobalt.` using `structured-smoke` and `semantic-review`. A successful smoke returns `{"marker":"cobalt"}` and provider-reported model and usage data when available. Missing credentials or model entitlement block actual external execution. The app makes a single attempt.

| Profile | Model | Qualification |
| --- | --- | --- |
| `semantic-review` | `gpt-6.1-sol` | Default. Existing v8 live evidence. |
| `semantic-review-6.2` | `gpt-6.2-sol` | Selectable. Verified offline for the shared limits. |

Both Sol models use the same application limits and the same four Semantic Judge modes through direct OpenAI Responses. Supported reasoning levels are `low`, `medium`, `high`, `xhigh` and `max`. The base profile IDs above use `MAF_OPENAI_REASONING_EFFORT` (default `medium`). The loader also registers effort-specific variants for the other levels, such as `semantic-review-high`, `semantic-review-max` and `semantic-review-6.2-low`. These are real runtime profiles with the same resource caps, not frontend-only options. The operations catalog exports all five levels per model. [Shared limits and verification](../../tasks/maf/TASK-MAF-002-semantic-judge-agent.md#shared-sol-limits-only--operator-decision) · [GPT-6.1 Sol](https://developers.openai.com/api/docs/models/gpt-6.1-sol) · [Model capabilities](https://developers.openai.com/api/docs/models)

The 10 configured model and reasoning profiles are eligible for Workbench selection. Historical v8 evidence applies only to the original GPT-6.1 Sol Medium configuration and remains visible as provenance. CLI invocations still require the caller-owned egress, classification, budget and evaluation checks.

## JSON invocation contract v1

Supply one UTF-8 JSON object on stdin and close the input stream. The installed `maf-agent` entry point and `hatch run python -m agent_runtime` use the same contract. Each JSON invocation writes one result envelope to stdout. Save the following synthetic example to `request.json`.

```json
{
  "schema_version": 1,
  "request_id": "marker-001",
  "agent_id": "structured-smoke",
  "profile_id": "semantic-review",
  "input": {"text": "The synthetic marker is cobalt."}
}
```

```sh
hatch run run --allow-external --data-classification synthetic < request.json
```

```powershell
Get-Content -Raw -Encoding UTF8 request.json | hatch run run --allow-external --data-classification synthetic
```

Use opaque IDs of up to 64 ASCII characters and select an agent and profile from the local registry. IDs start with a letter or digit and may also contain `_`, `.`, `:`, or `-`. The parser rejects IDs that start with `sk-` or `bearer`, extra request fields, and duplicate JSON keys. The smoke agent accepts `input.text` of 1–2,048 characters and returns a `marker` of 1–40 lowercase ASCII letters. External execution requires both `--allow-external` and a caller-asserted `--data-classification synthetic` or `--data-classification public`. The smoke command supplies the synthetic classification for its own fixture. [Transport DTOs](src/agent_runtime/contracts.py) · [Smoke fixture and schemas](src/agent_runtime/agents/structured_smoke.py)

The result contains `schema_version`, `request_id`, `agent_id`, `profile_id`, `outcome`, `output`, `error`, and `metadata`. An `ok` outcome carries the typed `output`. An `error` outcome carries an `error.code` and a null `output`. IDs may be null when a request cannot be decoded. Metadata contains the provider, requested and returned model IDs, runtime/prompt/output schema revisions, timing, correlation ID, usage, request and retry counts, and versioned cost estimates. Cost estimates use decimal strings. Unavailable provider model or usage information is `null`. Input, output, reasoning, and cached input token counts reflect provider reports when present.

## Agent operations

`hatch run run --operations-catalog` returns only the versioned local catalog. It reports execution eligibility, the shared Semantic Judge limits and the published OpenAI Standard rates. GPT-6.1 Sol is the default and GPT-6.2 Sol has the same offline-tested limits. [OpenAI API pricing](https://developers.openai.com/api/docs/pricing)

After the [Workbench operator setup](../workbench/api/README.md#local-agent-operations), use `hatch run run --use-operations-selection` with a version 1 Semantic Judge request that omits `profile_id`. The CLI reads the persisted selection at admission, binds its revision and emits the usual single terminal invocation result. Use `--record-operations` for an invocation with an explicitly pinned profile. Both modes retain the normal external-access and classification gates.

The checkout launcher initializes `.local/workbench-agent-operations` with `hatch run run --operations-catalog-to <absolute directory>`. The checkout calibration runner and recorded CLI invocations discover the initialized journal even from another terminal. A standalone installation can use `WORKBENCH_AGENT_OPERATIONS_DIR` to point to an existing journal. Calibration retains its pinned profile and report format.

The journal links admission, observed transport and validation stages to an opaque case and an invocation attempt. A pending invocation shows a reserve while terminal provider usage supplies the estimated cost. Validation diagnostics carry fixed reason codes and schema field names. A case result can include the validated answerability, category and grade, context sufficiency, or abstention. Calibration can also record an independently declared no-answer expectation. Prompt text, evidence, verdict payloads and credentials stay outside the journal.

A supervising caller can set `MAF_OPERATIONS_DIAGNOSTICS=1` to receive a `maf-operations-diagnostic ` JSON line on stderr when validation details are available. A `maf-operations-accounting ` JSON line reports additional observed usage, the estimate method and safe wire measurements when available. The terminal stdout version 1 envelope keeps its existing keys.

Runtime 0.4.0 adds an explicit `--result-schema-version 2`. The request stays version 1, and the four semantic input/output contracts are unchanged. Version 2 includes nullable, independently versioned `metadata.cache`, `input_measurement`, `quota`, and `accounting`, cache-write usage, accounting validity and estimate kind. Default stdout remains version 1 for existing strict consumers; select version 2 only after updating the caller's pinned runtime and metadata expectations. Legacy JSONL remains readable without the new fields, and historical charges are never recomputed. Every invocation still produces exactly one terminal stdout JSON object.

The CLI returns exit code `0` on success, `130` on cancellation, and `1` for other error envelopes. CLI option errors use argparse's exit code `2` and stderr. For a credential-free transport check, pipe the sample through `hatch run run` with no options. It emits `EGRESS_DISABLED` and reports zero provider requests.

| Error code | Condition |
| --- | --- |
| `INVALID_INPUT` | Malformed, unsupported, or oversized request |
| `UNKNOWN_AGENT`, `UNKNOWN_PROFILE` | Requested entry is absent from the local registry |
| `UNSUPPORTED_CAPABILITY`, `CONFIGURATION_ERROR` | Profile lacks an agent requirement or local settings are invalid |
| `EGRESS_DISABLED`, `MISSING_CREDENTIALS`, `PRIVACY_POLICY` | External execution was not authorized, the API key is unavailable, or a privacy check failed |
| `BUDGET_EXCEEDED` | The run budget is below the preflight estimate or provider-reported usage exceeds a token cap |
| `TIMEOUT`, `CANCELLED` | The invocation exceeded its deadline or was interrupted |
| `RATE_LIMITED`, `PROVIDER_FAILURE` | Provider rate limit or another upstream failure |
| `REFUSAL`, `INCOMPLETE_OUTPUT`, `INVALID_OUTPUT`, `RESPONSE_TOO_LARGE` | The response was refused, incomplete, schema-invalid, or over the response byte limit |

## Execution limits and estimated spend

| Limit | Per invocation |
| --- | --- |
| Stdin | 32,768 UTF-8 bytes (32 KiB, runtime 0.4.2 onward) |
| Conservative input admission ceiling | 32,768 units including prompt/schema/framing for either Sol profile; not provider-reported tokens |
| Provider-generated tokens, including reasoning | 32,000 for either Sol profile |
| Provider response body | 128 KiB |
| Provider execution deadline | 90 seconds after local admission (runtime 0.4.1 onward) |
| Provider requests / concurrency / retries | 1 / 1 / 0 |
| Estimated spend | USD 0.45 by default, configurable through `--max-cost-usd` up to USD 1 |

The standalone runtime reads the complete JSON envelope within the stdin limit. Profile admission separately adds the UTF-8 sizes of the validated input, instructions and output schema, and a 1,024-unit framing reserve. It checks this conservative estimate before external execution and checks reported usage after the call.

Maximum spend uses the full profile input and output caps, the Standard short-context 30-minute cache-write input rate and a regional allowance. Runtime 0.4.2 reserves USD 0.442112 per call for either configured Sol profile; previous 0.3.3–0.4.1 runs retain their USD 0.397056 reserve. Use the USD 0.45 default budget or set `--max-cost-usd` at or above the current reserve. The independent response-body ceiling is 128 KiB. Runtime 0.4.1 raised the execution deadline from 45 to 90 seconds for both models and every reasoning profile; the SDK and application use the same deadline. External process guards must allow additional startup/teardown time. The source-content token budget belongs to the caller and is separate from the full-request byte and conservative admission bounds. The reserve is a ceiling. A separate usage estimate requires a matching returned model and reported input and output counts. When the provider reports consistent cache reads and writes, ordinary input is the rest of the reported input. With incomplete cache breakdown, the estimate uses the higher input rate for uncategorized tokens. Inconsistent telemetry leaves the estimate unknown. Reasoning tokens are part of output. Actual billing can differ. Callers running multiple processes own their combined budget and concurrency. [OpenAI API pricing](https://developers.openai.com/api/docs/pricing) · [Prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching)

## Data handling

Use only synthetic input or material approved for external evaluation. Keep credentials, internal paths, private documents and private identifiers out of requests. The runtime treats submitted text as data and starts a fresh agent invocation with no tools, retrieval access, web search, or conversation carry-over. The provider adapter verifies `store=false` on the wire and allows only the fixed OpenAI Responses endpoint. OpenAI's separate abuse-monitoring and data retention policies still apply. [OpenAI API data controls](https://developers.openai.com/api/docs/guides/your-data)

Standard processing uses explicit 30-minute caching. The four current rubrics measure 286–504 tokens with the offline `o200k_base` estimator, below the 1,024-token minimum. Their `no-breakpoint/v1` layout preserves trusted top-level instructions and one separate user JSON message. A measured, approved static rubric at or above 1,024 uses `static-developer/v1`, with an explicit breakpoint on the trusted developer content and a routing key bound to its exact model, profile and schema. The developer content excludes caller data. Unmeasured revisions use the no-breakpoint layout. Measurements report accepted wire bytes and a rubric-only token estimate. Actual cache reuse is determined from provider-reported usage. [Prompt caching](https://developers.openai.com/api/docs/guides/prompt-caching)

### Explicit scoped cache controls

`--cache-layout` selects `auto` (default), `static`, `disabled`, or `scoped-reference`. Static public instructions can share an approved static prefix; user/reference data cannot. To permit a reusable question/reference prefix, the caller must supply all of `--cache-layout scoped-reference`, an opaque `--cache-scope`, and `--allow-cache-data-reuse`. The latter explicitly permits 30-minute retention of the supplied public/synthetic prefix. Ordinary external-access, source classification, credentials and budget checks apply independently on every request. A cache key never grants source access.

The adapter places reusable user data only in user-role text blocks and retains all unique candidate/context/answer material after the breakpoint. Concatenating the user blocks reconstructs the validated JSON exactly, preserving source order, offsets and hashes. Stable routing identities bind the exact model/profile, prompt/schema, layout, prefix and authorized scope. Exported scope/key identities are hashes. No padding, old verdict reuse, session history, extra provider call or retry is introduced.

For a scoped-reference request, `metadata.cache.scope_hash` is SHA-256 of the scope string's canonical JSON representation, encoded as UTF-8 (`ensure_ascii=False`, sorted keys, compact separators). The surrounding JSON string quotes are part of these bytes. It is not SHA-256 of the raw scope bytes. This scope observation remains present when a short prefix selects the no-breakpoint fallback. Zero-egress admission precedes adapter cache measurement, so it cannot by itself verify a caller's expected cache-observation hashes; verify that binding offline against the adapter before useful external execution.

The optional `tiktoken` estimator reads only existing, hash-verified `o200k_base` cache bytes. Set `TIKTOKEN_CACHE_DIR` to a directory already provisioned through an approved offline setup, or use the standard local tiktoken cache. Runtime never downloads tokenizer data. Missing assets or a prefix below the eligibility threshold produce an explicit no-breakpoint fallback; the invocation remains usable. Token estimates are non-billable and component estimates are not additive. Provider-returned read/write counts remain the cache-effectiveness evidence.

`--cache-layout disabled` provides the explicit no-cache rollback. Keep result schema 1 for an unmodified old consumer. A new DATASET-002 workload should freeze the selected result version, cache policy/scope/layout, tariff fingerprint and exact source/model/prompt/schema/runtime binding before execution. Existing checkpoints from a different binding do not become cache hits. Actual cache hit rate and net estimated savings are **not observed** until a useful authorized workload reports them; this engineering delivery requires no new paid calibration.

### Safe diagnostics and accounting

The guarded, SDK-serialized request supplies byte counts for instructions, output schema, full input, reference/source data, candidate/context/answer and framing controls. When verified tokenizer assets are available, corresponding token estimates are reported separately from provider usage. The metadata contains counts and fixed revisions only, never prompt bodies or hidden reasoning.

Quota metadata contains only validated known request/token limits, remaining values, reset delays and Retry-After observations from allowlisted provider headers. Missing or invalid values remain unknown. MAF does not turn these observations into aggregate pacing or hidden retries; DATASET-002 owns scheduling and resume.

Accounting separates ordinary input, cache reads, cache writes and output. Reasoning is a subset of output and is never charged twice. Versioned tariff fingerprints and the existing regional allowance identify estimates rather than invoices. Exact-category observations can report a counterfactual ordinary-input cost and signed net savings; cache writes can make savings negative. Partial telemetry yields a conservative upper estimate or unknown cost, with coverage and reason. When total input/output are known, the ordinary-input counterfactual can still be known while actual cache cost and savings remain unresolved. The calibration summary reports cache-efficiency coverage without excluding failed physical attempts or inventing unknown categories as zero.

The CLI keeps provider diagnostics, raw payloads, credentials and reasoning traces out of logs. Structured output is returned to the caller over stdout. The caller owns the handling of both the input it submits and the output it receives.

## Qualification

Disconnect the caller or remove the standalone app to roll back. Workbench startup and RAG data require no migration. [Offline checks and live smoke status](../../tasks/maf/TASK-MAF-001-standalone-agent-runtime.md)
