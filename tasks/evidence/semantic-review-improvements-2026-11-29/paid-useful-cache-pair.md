# Useful evidence assessments: observed provider cache reuse

**Created:** 2026-11-29  
**Updated:** 2026-11-29  
**Status:** The bounded useful-pair cache gate passed. The full OPEN audit remains incomplete.

Two previously unattempted public `EXT-ART-001` evidence candidates were assessed with GPT-6.1 Sol medium, runtime 0.4.3, `judge_evidence/5` and `explicit-30m/v3`. Both returned validated successful judgments. These were missing work inside the already reviewed six-family cohort, with unchanged questions, references and candidate bytes. Neither request used an independent replicate namespace. No source derivation, paid requalification, padding or error probe was performed.

The exact 109-case manifest contains 105 unique requests; zero-egress admission accepted all 105 and blocked none. Only the first two requests were authorized for this execution. Both share the exact authorized reusable prefix and cache key; the local prefix estimate was 1,509 tokens. Actual provider observations establish the following narrower result.

| Observation | First useful assessment | Second useful assessment |
| --- | ---: | ---: |
| Successful physical requests | 1 | 1 |
| Input tokens | 1,458 | 1,537 |
| Output tokens | 248 | 392 |
| Reasoning tokens, already included in output | 0 | 148 |
| Cache write tokens | 1,359 | 0 |
| Cache read tokens | 0 | 1,359 |
| Token-derived cost estimate, USD | 0.00668305 | 0.00485309 |

The pair contains one cold write and one warm read: **1/2 eligible calls read cache**, with **1,359 / 2,995 = 45.38%** read share. Exact-category estimated cost is **USD 0.01153614**, versus **USD 0.0136290** without cache for the same observed input/output; net estimated savings are **USD 0.00209286**, including the cold write premium. These are token-derived estimates, not an invoice or an account-credit reconciliation. Two purposive observations do not establish a population hit rate, future reuse guarantee or full-audit quality pass.

The same original USD 20 aggregate authority covers every historical and new attempt. The boundary moved from 408 to 410 physical/uncertain attempts, known estimated cost from USD 4.2114160 to **USD 4.22295214**, and retained unknown reserves remain **USD 1.191168**. Known plus held is **USD 5.41412014**, leaving **USD 14.58587986** uncommitted. No reserve was released, cost repriced or monetary ledger replaced. Final ledger SHA256 is `9b0ed1e4c23f8cc759a44c3e9b1deba0c36dbdf2b16fc1b5f78ded2b4a6a0ee0`: 409 completed attempts, one uncertain and zero in flight.

The new operations segment `2667bd442c734786b73cfec27ff3d5a5` links directly to the actual preceding assessment `15facb286c004e15bde87b358832e9cc`. Existing source operations and historical v2 receipts remain unchanged. An independent checkpoint-only replay authenticated both exact original-producer results, verified current material and receipts, made **zero new physical requests**, and left the ledger unchanged. It selected only these two frozen IDs and could not dispatch candidates three or four.

Actual HTTP readback exposed a separate metadata bug: the caller's operations allowlist omitted the new v3 policy string. Original results correctly recorded v3, while the journal lacked that field and the legacy API default displayed v2. The allowlist now preserves explicit v3 prospectively. Workbench's existing projection corrects a missing field only for the immutable Semantic Judge 0.4.3 runtime contract; explicit policies and older defaults remain unchanged. Four HTTP regressions verify those cases and byte-identical historical journals. No judgment or financial record was changed to repair the display.

Protected rejected-output capture was explicitly enabled for this useful pair. Both judgments passed, so this run establishes no rejected-output artifact or live rejected-output replay claim; that feature's privacy, binding, limits and offline revalidation are covered by the separate MAF checks.

[Sanitized metadata and immutable hash pointers](paid-useful-cache-pair.json) record the original plan, admission, source/capture/reference authority, operations lineage, producer receipts and separate per-call observations. Canonical JSON SHA256: `b958594fb449e3c04e7c23620ea44830e031fcd0800291897985464498c50979`. Raw source, questions, references, verdict bodies, provider request IDs and credentials are absent.

Caller verification before the pair: **273 tests passed**, scoped Ruff E/F/I and formatting passed. The suite covers assessment-only lineage, mixed producers, strict identity changes, independent namespaces, cache-only replay at the cap, budget amendments, exact physical deduplication, separate v2/v3 metrics and opt-in capture privacy. The final standalone MAF suite passed **289 tests, 1 Windows skip** with configured lint/type checks and verified wheel/sdist contents. Full-audit judgments, corrected ranking/context metrics, holdout and answer-quality gates remain open.
