# AI-generated label placement (brand kit)

**Owner decision (kanban t_e6eeb3ee):** the disclosure stays **visible**. It is intentionally
smaller and lower-profile than the previous design, but it is not removed, not hidden and not
reduced to metadata only. Removing or concealing synthetic-origin disclosure would violate
`docs/GUARDRAILS.md` H3 and section 2 (permanently rejected) and breaks the RUNBOOK Instagram compliance
checklist.

**Text:** `AI-GENERATED • fictional character`
**Font:** sans (Arial / Segoe UI), white on a black plate.
**Plate opacity:** alpha 110 (was 165) — legible at feed size, visually quieter.
**Font size:** `0.015 × image height` (was `0.028`), floor 11 px so small images stay readable.
**Placement:** bottom-left, corner-anchored. Outer edge inset `1.8%` of width from the left and
`1.8%` of height from the bottom; inner padding `2.2%` of width / `1.4%` of height.
**Measured footprint:** 287 × 39 px on a 1024² render at (18, 967); ~371 × 51 px on a 1080×1350
portrait at (19, 1275). Roughly half the area of the previous bar.
**Crop survival:** corner anchoring means a top crop of up to 30% and a right crop of up to 25%
leave the entire mark intact. Cropping from the bottom or left would require removing the corner
the mark is anchored to.
**Config:** every value lives in `backend/app/services/labeling.py::LABEL_SPEC`; the pipeline never
overrides it per-render.
**Also (unchanged):** PNG text metadata (`studio.ai_generated`, `studio.synthetic_origin`) and a
`.c2pa.json` sidecar. The pipeline never strips any of the three layers.

Tests pinning this: `backend/tests/test_labeling.py` — corner placement, shrink vs. the old
geometry, survival under top/right crops, single-place configurability, all three layers present,
and an explicit guard that the plate stays legible (alpha ≥ 80, height ≥ 12 px).
