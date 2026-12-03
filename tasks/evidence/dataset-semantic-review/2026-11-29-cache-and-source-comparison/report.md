# Cache and source-review checkpoint

**Created:** 2026-11-29  
**Status:** IN_PROGRESS. This immutable checkpoint describes the settled 648-attempt
financial cut and 57 completed MAF 0.4.5 invocations. Later execution continues.

| Mode | Completed calls | Usage known / unknown | Actual cache-read hits | Cache-read / write tokens | Net cache saving on known calls, USD |
| --- | ---: | ---: | ---: | ---: | ---: |
| Evidence judge | 15 | 15 / 0 | 13 / 15 | 15,943 / 2,459 | +0.03196842 |
| Context judge | 42 | 37 / 5 | 1 / 37 | 1,065 / 11,222 | −0.00394625 |
| Combined | 57 | 52 / 5 | 14 / 52 | 17,008 / 13,681 | +0.02802217 |

These are provider-reported cache counters from authenticated original results.
Cache write premiums are included. The five timed-out context calls have unknown
usage and cost; they are retained in the 42-call denominator and are never assigned
zero. The evidence and context hit rates differ substantially. The combined saving
is an estimate for exactly 52 usage-known calls, not a saving for the full dataset.

Observed invocation elapsed p50/p95 is 9,012/11,905 ms for evidence and
25,080/90,006 ms for context; the context elapsed sample includes timeouts. These
observations establish no causal cache-related speedup.

At this financial cut, known estimated cost is **USD 7.37986865**, retained unknown
holds **USD 8.766208**, and known plus held **USD 16.14607665 / 20**. These are
shared financial totals, not the cost of the 57-call sample and not an OpenAI
invoice. No hold was released. Generation and separate answer assessments share
the money authority while contributing zero DATASET-002 quality observations.

The [progressive-intake checkpoint](../2026-11-29-progressive-intake/report.md)
records the 32,768-token working window and complete original-file coverage.
Larger files continue through verified windows, preserving offsets and suffixes.
Completing that intake check does not mean the model semantically judged every
original file as one complete document.

The separate [source-derived cohort diagnostic](../../semantic-review-improvements-2026-11-29/source-score-diagnostic.md)
authenticates 73 candidate occurrences and 303 repeated selected positions.
It preserves raw model grades and primary quarantines. Independent context
comparison is being added as a separate layer; typed validity alone is not source
agreement. Conflicting historical LIT-020 source controls receive an explicit
additive source adjudication, with old records preserved.

Full OPEN scope remains 102 families, 306 questions, 1,241 occurrences and
918 logical contexts. Only 101 families / 303 variants currently meet source
admission; one lost native source result and eight old candidate output errors
remain explicit. Full-population point metrics and production PASS are unavailable.
The private question/answer HTML retains every query, actual Judge response,
per-call metrics, errors and unobserved cases.

[Exact aggregate observations and evidence digests](metrics.json) accompany this
checkpoint. No new provider call was made to prepare it. Earlier reports are
historical immutable snapshots.
