# Decision register — Studio integration plan

Owner: Abhishek Porwal · Created: 2026-11-24 · Status of each entry noted inline.
Decisions marked **provisional** were not answered in the interactive prompt (timed out);
they follow the plan's recommended option and can be changed without rework up to the phase
named in "reversibility".

| ID | Decision | Choice | Status | Reversibility |
|---|---|---|---|---|
| D1 | Live Instagram publishing | Dry-run + copy-payload helper; no tunnel, H1 intact | **provisional** | Free until Phase 4 code lands; changing later only affects publish UI |
| D2 | Video content kind | Ship Ken-Burns ffmpeg fallback as Studio kind `video` | **provisional** | Free — additive feature flag `feature_video` |
| D3 | Auth | Localhost-trust, documented boundary | **provisional** | Free until Phase 7; adding a PIN later is additive |
| D4 | Packaging | Production build served by FastAPI on one port; Vite dev kept for development | **provisional** | Free until Phase 6; dev proxy stays either way |
| D5 | Scoring integrity | Fail closed: rendered anchor required before image generation; unscored items cannot be approved; every metric carries `n=` | **provisional** | Free until Phase 3; after that it touches pipeline behaviour |

## Rationale and guardrail impact

**D1.** RUNBOOK §5 itself states live Graph API publishing requires a public URL/tunnel. H1 forbids
non-local model calls but does not literally forbid the user's own Instagram traffic; however a
tunnel would put the studio's operation on the public internet and complicate the offline story.
Keeping dry-run + a payload-copy helper means the app never initiates live publishing, H1 stays
unamended, and the human still posts openly. Changing to a tunnel requires a GUARDRAILS §4
amendment recorded in this file plus an AuditLog entry — never a code-only change.

**D2.** `video_fallback.py` is already implemented, costs zero VRAM, burns the disclosure label,
and gives the personas a reel format. Off by default behind `feature_video`.

**D3.** Single-user local app bound to 127.0.0.1. Document the trust boundary in the RUNBOOK:
anyone with access to the machine can drive the app. A PIN is deferred, not rejected.

**D4.** One origin removes the `/api/api` proxy hack and makes the app feel like one product.
Vite dev server remains for frontend work.

**D5.** `content_service.py:330` currently assigns `consistency_score = 1.0` when no canonical
reference exists. That passes the gate with no evidence and makes `/metrics` read `mean=1.0`
from a single row. Fail-closed matches the H5/S4 evidence duty: no anchor → no image draft →
nothing to approve. Metrics must show sample counts so a one-row mean is never mistaken for
quality.

## Incidents found during Phase 0 (for tracking)

| ID | Finding | Where | Plan item |
|---|---|---|---|
| I1 | Scheduler jobs registered with `next_run: null` — cadence drafts never fire | `/health`, `scheduler.py::sync_jobs` (`next_run_time=None`) | Phase 4 |
| I2 | Only 1/13 content items has a consistency score; that score is the fake `1.0` anchor | DB query, `content_service.py:330` | G15 / D5 |
| I3 | MILESTONES "Known data caveat" describes 6 rejected @0.0 rows that no longer exist | `docs/MILESTONES.md` §Known data caveat | Correct the doc in Phase 7 |

## How to change a decision

Reply with the ID and the new choice. Changes before the reversibility point are a one-line edit
here plus a commit; changes after it are scoped as a new kanban card.
