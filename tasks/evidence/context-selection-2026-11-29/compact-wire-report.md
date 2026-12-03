# Compact citation wire: matched OPEN experiment

**Created:** 2026-11-29
**Updated:** 2026-11-29
**Status:** Development gain demonstrated; promotion requires the frozen independent holdout and unchanged quality gates.
**Owner:** [EVIDENCE-002](../../quality/TASK-RAG-EVIDENCE-002-bounded-context-and-required-facet-coverage.md).
**Evidence:** [Sanitized metrics](compact-wire-metrics.json).

The explicit `compact_citations` format changes only serialization. Model-visible evidence keeps each selected occurrence's original whole text and citation ID, a workspace/generation scope, an untrusted-data boundary and the hash of its ordered full provenance catalogue. The caller retains the complete locator sidecar and verifies the exact wire/catalogue binding before model admission. Full provenance remains the default. Neither source text nor the actual evaluated context is silently truncated or summarized.

The frozen comparison uses identical Dense50 candidate pools, ranked-prefix selection, ten-item cap, tokenizer and 2,048/4,096 budgets across all 306 OPEN questions. The 261 answerable variants and 87 correlated families define fact-coverage denominators; 45 no-answer variants are not treated as answered merely because retrieval has hits. All 2,448 packs froze before reference scoring, with zero provider/model calls, database changes or holdout accesses.

| Budget | Full provenance complete contexts | Compact citations | Gained / lost |
| --- | ---: | ---: | ---: |
| 2,048 source tokens | 240/261 | 240/261 | 0 / 0 |
| 4,096 source tokens | 246/261 | 246/261 | 0 / 0 |
| 2,048 serialized tokens | 223/261 | 236/261 | 13 / 0 |
| 4,096 serialized tokens | 242/261 | 245/261 | 3 / 0 |

Source-budget controls confirm that the gain comes from reduced wire overhead rather than a changed ranking or source budget. At 4,096 serialized tokens, 245/261 is 93.87% all-facet coverage, below the unchanged 95% gate. Candidate recall also remains unchanged. Better serialization alone therefore does not qualify the retrieval system, generated answers or a production default.

The measured packer source is preserved with digest `36384b47be3dcdd46481c7990bf37972b7c3c1149c84547a35d67a598d3ed4be`. Before any heldout scoring, generic native-PDF coordinate/locator support was added and independently checked against 18,972 historical OPEN wire strings and provenance catalogues: no selected content, order, wire bytes or catalogue digest changed. The first frozen holdout packer digest is `81d47293662fc6c7253ac4c7146812e9f0548d918f40a24c91e82456ad48d056`. Native PDF spans describe the prepared extracted projection and remain bound to the original binary digest and verified page/block/cell metadata; they are never binary character offsets.

After that run was interrupted without scoring, source files were archived before an explicitly declared diagnostics-only amendment. The fresh run uses packer `cbf327d15ce7eb1845080506f9a59b2cf024a4a1b977823355f8ae74996c469d`. [Independent parity](../semantic-review-improvements-2026-11-29/decision-codec-independent-parity.json) checks all 21,420 OPEN packs across seven experiments: selected IDs/order/source bytes, both token totals, exact wire/catalogue, prior decision fields and the complete token-counter call sequence match the archived codec. New metadata records existing trial counts and finite omission reasons; no selection or policy parameter changes and no heldout label access or reselection informed this amendment.

The private protocol, source snapshot, original pools, frozen/scored packs and hashes remain with the existing protected evaluation owner. Published metrics contain aggregates and fingerprints only. Independent holdout results and answer-quality measurements are reported separately, without tuning this policy on heldout outcomes.
