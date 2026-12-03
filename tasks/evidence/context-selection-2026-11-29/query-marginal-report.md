# Query-term marginal ranking: matched OPEN experiment

**Created:** 2026-11-29
**Updated:** 2026-11-29
**Status:** NO-GO for promotion; bounded engineering and the declared development experiment are complete.
**Owner:** [EVIDENCE-002](../../quality/TASK-RAG-EVIDENCE-002-bounded-context-and-required-facet-coverage.md).
**Evidence:** [Sanitized metrics](query-marginal-metrics.json).

The pure `retrieval/context_marginal.py` owner ranks authorized original occurrences using observed question terms, clause hints, candidate-pool IDF, an original-rank prior and aligned source overlap. The original first-ranked candidate remains anchored. The method is a lexical marginal-information proxy: it neither measures semantic sufficiency nor receives frozen answers, reference facts or judge output. All 50 candidates remain a permutation of the unchanged scoped pool; whole source text and provenance are preserved.

The predeclared comparison changes only ranking, with relevance weights 0.5 and 0.8. Each ranking feeds the unchanged ranked-prefix packer. All 306 OPEN questions, 261 answerable variants, 87 correlated families, two budgets, two budget units and the ten-item cap match the control. All 612 alternative permutations and 3,672 packs froze before scoring. There were zero provider calls, model calls, database changes or holdout accesses.

| Budget | Original ranking | Weight 0.5: complete; gained/lost | Weight 0.8: complete; gained/lost |
| --- | ---: | ---: | ---: |
| 2,048 source tokens | 240/261 | 238; 1/3 | 239; 0/1 |
| 4,096 source tokens | 246/261 | 246; 2/2 | 246; 1/1 |
| 2,048 serialized tokens | 223/261 | 224; 3/2 | 225; 2/0 |
| 4,096 serialized tokens | 242/261 | 241; 1/2 | 242; 1/1 |

Small gains at one serialized budget do not establish consistent improvement. Other budgets regress or exchange gains for losses, and family-clustered intervals do not establish a general winner. Neither alternative is promoted or combined with other interventions on the holdout. The original source-token control remains 246/261; ranking does not repair the nine required-facet observations missing from Dense50.

Independent checks verified all 612 exact permutations, source/scope hashes, original anchor, unchanged candidate material, actual serialized token counts and every budget. The immutable frozen-pack digest is `2c993995a41c481ad80d565df1bc98930e89fed329ca876254bea3bc4d293968`. The measured marginal-policy digest is `164e235aebcaf8b30fbf0dfcf385c9ed7c4636715e213a76db9740b523dae609`; a later conservative native-PDF overlap guard is separate and does not change these original-text inputs.

The original marginal-policy file bytes were not archived separately; its fingerprint and frozen outputs remain, and the replay driver was preserved. Compatibility of the later native-coordinate guard was verified against the original-text experiment inputs. This supports output verification, not a claim that an exact historical policy-source archive is available.

The first summary mistakenly reused its `arms` key for declaration metadata, masking the computed aggregate table and selection timings. Its bytes and the original protocol, replay source, frozen packs and scored packs are preserved. An additive projection reconstructs coverage/count/token aggregates directly from the unchanged scored packs, without rerunning selection. Lost selection timings remain explicitly unavailable as `NOT_RETAINED_SUMMARY_NAME_COLLISION`; ranking timings were retained. No timing was fabricated. Semantic useful-evidence precision, answer faithfulness, citation precision and generated-answer cost remain separate measurements.
