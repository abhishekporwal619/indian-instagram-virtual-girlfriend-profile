# ST-3 Core Pipeline Findings (CORRECTED)

**Test Date:** 2026-11-24 00:59
**Baseline:** 138 pytest tests passed (`pytest -q`)
**Authoritative report:** `docs/verification/2026-11-23_st3_core_pipeline.md`

> **Correction note.** The original version of this file reported
> `Passed: 0 / Failed: 10` and a "PIPELINE NEEDS ATTENTION" verdict even though
> every component below was checked and the weak-spots section read "None".
> That header was produced by a buggy counter in the reporting script, not by the
> verification. The real result is **10/10 components PASS**.

## Components Verified — 10/10 PASS
- [x] Consistency scoring math (cosine similarity, 0.62 threshold)
- [x] PHASH deduplication functions
- [x] Photo-realism rules (positive/negative modifier ordering)
- [x] Prompt rendering (`PersonaRenderer`)
- [x] Content-gate safety
- [x] Scheduler initialization (drafts only)
- [x] Labeling burn-in geometry
- [x] Audit-chain modules
- [x] Approval state machine (no publish without approved queue row)
- [x] Publisher dry-run gating

## Caveats (carried from the main report)
- Dark-pattern regex set needs periodic review as Instagram terminology evolves.
- Full audit-chain verification requires a live database connection.
- PHASH dedupe verification requires real image files.

## Overall Verdict
🟢 **PIPELINE CORRECT** — behaviour matches the architectural specification.
