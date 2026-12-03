# Frozen R2 compact citation wire qualification

**Created:** 2026-11-29
**Updated:** 2026-11-29
**Status:** NO_GO — the unchanged 95% all-required-fact gate fails.
**Owner:** [EVIDENCE-002](../../quality/TASK-RAG-EVIDENCE-002-bounded-context-and-required-facet-coverage.md).
**Evidence:** [Sanitized metrics](holdout-wire-metrics.json).

The existing frozen R2 holdout was executed against actual ingestion, qualified Qwen3
4B embeddings, governed admission and exact Dense50 retrieval. All 630 queries agreed
with the independently executed PostgreSQL float32 oracle. All 5,040 whole-occurrence
packs froze before references were loaded for scoring. The experiment covers 22
original sources, 852 active chunks, 210 families and EN/RU/UK variants. The answerable
denominator is 453 variants from 151 correlated families; 177 no-answer variants are
not treated as successfully abstained merely because retrieval returns results.
The successful corpus backfill records 114 physical local embedding requests for
852 inputs, followed by 630 actual query-embedding observations. Local capacity
qualification is a separate measured workload, and these counts are not a claim
about every local request across interrupted attempts.

Only the preregistered full-provenance versus compact-citation wire format changes.
Candidate pools, native ranks, ten-item cap, selected-source policy, tokenizer and
budgets remain fixed. The complete scoped provenance catalogue stays beside the
compact wire and is authenticated before model admission. There is no holdout tuning.

| Budget | Full provenance complete contexts | Compact citations | Gained / lost |
| --- | ---: | ---: | ---: |
| 2,048 source tokens | 382/453 | 382/453 | 0 / 0 |
| 4,096 source tokens | 409/453 | 409/453 | 0 / 0 |
| 2,048 serialized tokens | 344/453 | 368/453 | 24 / 0 |
| 4,096 serialized tokens | 391/453 | 395/453 | 4 / 0 |

At 4,096 serialized tokens, compact wire reaches **395/453 (87.20%)**, below 95%.
The development wire-efficiency gain replicates on held-out data, with four gains and
zero regressions at that budget, but does not qualify a production default or answer
generation. Source-budget controls select identical evidence. Indexed source coverage
can support 453/453 complete contexts; the unchanged Dense50 pool can
support 448/453. First-loss and missing-fact counts are reported separately
in the metrics, without inventing relevance grades or similarity-based sufficiency.

Family-clustered uncertainty uses the existing scorer: reduce correlated translations
within families, then 2,000 bootstrap resamples with the existing fixed seed. Actual
HTTP and pack-selection p50/p95/p99 observations and bounded decision-event coverage
are included. These are retrieval/context timings, not generated-answer latency.

The historical v3 attempt stopped with 423 durable query partials when its host runtime
stopped; those partials remain unchanged and unscored. V4 uses a fresh owned database
and complete run, rather than combining observations from different index generations.
Expired capacity was remeasured by the existing qualification owner; failed startup
and contention attempts did not relax timeouts, limits or admission. The successful
measurement is 622,592 TPM on a shared GPU. The temporary pause of the unused owned
reranker was reversed after completion. The owned database was dropped and the main
database was untouched.

Before v4 predictions, an additive metadata amendment recorded actual selection costs,
deduplication targets and fusion provenance. Independent replay verified 21,420 OPEN
packs against the archived codec, including identical selected order, wire bytes,
provenance catalogue and token-counter call sequence. End-of-run checks match all
protocol-pinned selector, wrapper and runner hashes; final source snapshots and frozen
prediction hashes are retained privately. This diagnostic amendment changes no ranking
or selection policy.

No paid provider call was required. Full relevance nDCG/recall, no-answer acceptance,
answer faithfulness and citation correctness are not inferred from known-fact coverage.
The separate 627-question ANSWER holdout remains unexecuted and outside tuning. Query
texts, reference facts, source identities and locators remain private; this report
publishes aggregates and content hashes only.

The additive [ranked-cutoff diagnostic](ranked-fact-cutoff-metrics.json) reuses only
the original immutable predictions, ingestion mapping and existing exact source/PDF
fact scorer. It performs no retrieval, selection, SQL or provider call.

| Ranked cutoff, before context budget | Complete variants / 453 | Known required-fact instances / 738 |
| --- | ---: | ---: |
| 1 | 259 | 451 |
| 5 | 379 | 636 |
| 10 | 415 | 691 |
| 20 | 436 | 720 |
| 50 | 448 | 733 |

Every actual 4,096 serialized-token pack is verified to be a subset of its original
top ten. The unbudgeted top-ten value is therefore a real ceiling for those arms.
Of 453 originally answerable variants, five first lose complete evidence in Dense50,
33 more at the ten-item rank cap, and 24/20 more in full/compact wire packing.
The corresponding disjoint fact-instance losses are 5 candidate, 42 rank-cap and
36/30 budget omissions. These are known-fact stage losses, not semantic relevance
grades or generated-answer failures. The top-20 observation does not select a new
policy, authorize heldout tuning or change the failed release gate.
