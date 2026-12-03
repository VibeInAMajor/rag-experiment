# Additive admission preserves incremental evaluation recovery

**Created:** 2026-11-29  
**Updated:** 2026-11-29  
**Status:** Engineering correction verified with zero provider calls. Full OPEN evaluation remains partial.

The metadata allowlist correction changed the caller source hash. Running the actual canonical v3 preflight with external access disabled produced fresh current-source receipts, then correctly refused to replace its original frozen admission: `FROZEN_ARTIFACT_CHANGED:assessment-admission.json`. Consequently, the ordinary continuation would also reject that stale admission. This was a reproducible continuation defect, independent of the already successful paid cache pair.

The existing preflight owner now accepts an explicit opaque `--admission-revision` on preflight and execution. The selected revision stores the same admission contract beneath the canonical batch's `admission-revisions/<revision>/` directory. Execution still checks the exact frozen plan, runtime, inputs, source scope, current caller/preflight code and receipt integrity. A copied stale admission remains rejected. No current version is selected automatically, no runtime arm or semantic identity changes, and no financial gate is relaxed.

The canonical operations directory is retained, so admission preparation cannot manufacture another operations segment or detach original producer receipts. Existing validated results remain reusable; only genuinely pending unique requests can reach the bounded scheduler. A dispatch declaration records the explicit admission revision and its hash. Reports preserve original and revised offline receipt decisions separately from physical requests.

The real additive revision **`caller-v3-observations-v1`** admitted **105/105 unique requests**, representing 109 logical cases, with zero blocks and **zero provider calls**. Its unchanged assessment manifest is `2a56b4144a080b3876bd1aadcaedb88463f1f4eba4985d63bd3450c73f3187cf`; its current preflight hash is `3c86de708132e429105bb42118dce9a1ab850f53c11378157dd9fa4f6a326c8e`. Both bound source hashes were checked against the current files after preparation.

Byte-hash comparison verified **222 historical files unchanged**, covering original plans, admission and receipts, completed results, checkpoints, operations identity and aggregate ledger. Read-only receipt verification authenticated the two completed useful assessments and identified **103 unique pending requests** plus four duplicate logical contexts. Pending transport was intercepted in the offline regression; no paid continuation was performed.

The same ledger remains at **410 physical/uncertain attempts**, 409 completed, one uncertain and zero in flight. Known estimated cost is **USD 4.22295214**, held unknown reserves **USD 1.191168**, their sum **USD 5.41412014**, and uncommitted authority **USD 14.58587986** under the original shared USD 20 ceiling. These are estimates and admission reserves, not an invoice. The ledger's unchanged SHA256 is `9b0ed1e4c23f8cc759a44c3e9b1deba0c36dbdf2b16fc1b5f78ded2b4a6a0ee0`.

Verification: **339 unified tests passed**, scoped Ruff E/F/I and formatting passed, and an independent review ran nine focused controls and returned READY. Controls cover immutable old receipts after a caller change, invalid alias paths, current-source equality, stale aliases, original-producer checkpoint authentication, unchanged budget, pending-only selection, canonical operations placement and report discovery. A real read-only global report passed with status `PARTIAL_OPEN_AUDIT` and hash `29bf8b4d151299aec0e8cac8679dec37ce782a6264b07ce8c5507d389779bfd7`.

[Sanitized metadata](additive-readmission.json) contains hashes and aggregate counts, without source material, full requests, verdict bodies or credentials. No additional paid request, full corrected OPEN audit, retrieval holdout or answer-quality evaluation was run in this follow-up.
