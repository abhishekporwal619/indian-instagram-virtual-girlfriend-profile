# CONSISTENCY_RUBRIC.md — identity consistency accept/reject (task `t_54c4d672`)

Normative parent: `docs/GUARDRAILS.md` H5/S4. Consumed by `t_4b94b9ae` (scoring loop) and
`t_504f1e46` (regression after model changes).

---

## 1. What is compared

Every rendered image is compared against the persona's **canonical reference sheet** — four views
(front, 3/4, profile, neutral) that were rendered from the locked descriptors. The **front** view
is the identity anchor; every other view is rendered with `ip_adapter` conditioning on the front
view so the four views stay one face instead of a loosely-related family (docs/LOCAL_STACK.md section 4.1).

- **Embedding model:** InsightFace `buffalo_l`, 512-d `normed_embedding`, local ONNX Runtime (CPU).
- **Metric:** cosine similarity between the candidate's primary face embedding and each reference
  view's embedding; the **score = max over the four views**.
- **No face found:** the render is rejected with reason `no_face` (audit `score` row).

## 2. Accept / reject threshold

|| Score (max cosine vs reference) | Verdict |
||---|---|
|| **≥ 0.62** | **ACCEPT** — proceeds to labelling → draft → approval queue |
|| **< 0.62** | **REJECT** — retry with the next seed (bounded), then `rejected` |

**0.62** remains the threshold. With IP-Adapter the anchor front view supplies the identity that
text prompts cannot hold; all other views are conditioned on it. The threshold was validated
against same-person vs cross-person drift (measured in the 12-shot matrix; same-person
clusters at 0.68–0.93, wrong persona < 0.45). The threshold is a project constant
(`STUDIO_CONSISTENCY_THRESHOLD`, default `0.62`) and is re-validated whenever the image model,
IP-Adapter, or reference sheet changes.

## 3. Drift measurement

- **Per-render:** the max cosine and the per-view scores are stored on `ContentItem`
  (`consistency_score` + `full_prompt` + `seed` + `model_hash`).
- **Rolling drift:** the studio tracks the mean score of the last 20 accepted renders per persona.
  A drop of **> 0.05** versus the previous window raises a `drift_alert` (audit + dashboard metric).
- **Model-change regression:** any change to `model_hash` (checkpoint, LoRA, IP-Adapter, VAE)
  requires the 12-shot matrix to be re-run before the kit is marked active again
  (`IdentityKit.status=superseded` until the matrix passes).

## 4. 12-shot regression matrix

Per persona, `assets/personas/<slug>/matrix/` holds 12 renders crossing:

| Dimension | Values |
|---|---|
| Pose | front, 3/4, profile |
| Lighting | soft window, courtyard shade |
| Outfit | wardrobe A (kit), wardrobe B (kit alt) |
| Location | kitchen/table, courtyard, market/café |

12 = 3 poses × 2 lighting × 2 outfits (location alternates per pose). Each shot is scored against
the reference sheet; `assets/personas/<slug>/matrix/scores.json` records `{shot, seed, score,
verdict}`. The matrix passes when **≥ 11/12** shots are ≥ 0.62.

## 5. Fallback scorer (labelled, never silent)

If InsightFace is unavailable, `HashEmbedder` (16×16 pHash bits as a ±1 vector) is used **only**
when `STUDIO_ALLOW_HASH_EMBEDDER=1`, and every such score is tagged `embedder="phash"` and is not
accepted as proof of the rubric threshold. In production the InsightFace path is the default and
is what the acceptance matrix uses.

## 6. Dedupe

Near-duplicate renders (pHash Hamming distance ≤ 5) of an already-published item are rejected with
reason `near_duplicate` — this prevents the profile from posting the same image twice.

## 7. Provenance

`ContentItem` stores `seed`, `full_prompt`, `model_hash`, `consistency_score`, `dedupe_phash` and
the labelled payload path. Any accepted image can be traced back to the exact model + prompt + seed
+ reference sheet version.

Signed: `@designer` (task `t_54c4d672`) · 2026-11-21 · evidence: `assets/personas/<slug>/matrix/scores.json`.
