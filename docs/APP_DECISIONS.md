# Decision register — Studio integration plan

Owner: Abhishek Porwal · Created: 2026-11-24 · Status of each entry noted inline.
Decisions marked **provisional** were not answered in the interactive prompt (timed out);
they follow the plan's recommended option and can be changed without rework up to the phase
named in "reversibility".

| ID | Decision | Choice | Status | Reversibility |
|---|---|---|---|---|
| D1 | Live Instagram publishing | Three supported paths: **(A)** direct Graph API with an owner-supplied token in the app, **(B)** Hermes drives the **studio app itself** (local UI/API) under owner supervision, **(C)** manual export / user posts by hand. No tunnel; no browser automation of instagram.com | **confirmed** (path B clarified 2026-11-24) | Free until Phase 4 code lands; changing later only affects publish UI |
| D2 | Video content kind | Ship Ken-Burns ffmpeg fallback as Studio kind `video` | **confirmed** (owner delegated) | Free — additive feature flag `feature_video` |
| D3 | Auth | Localhost-trust, documented boundary | **confirmed** (owner delegated) | Free until Phase 7; adding a PIN later is additive |
| D4 | Packaging | Production build served by FastAPI on one port; Vite dev kept for development | **confirmed** (owner delegated) | Free until Phase 6; dev proxy stays either way |
| D5 | Scoring integrity | Fail closed: rendered anchor required before image generation; unscored items cannot be approved; every metric carries `n=` | **confirmed** (owner delegated) | Free until Phase 3; after that it touches pipeline behaviour |

## Rationale and guardrail impact

**D1.** Owner answer (2026-11-24): publishing may go through **(A)** the API provided in the app,
**(B)** Hermes taking control of the app through a browser, or **(C)** manual profile editing.
Recorded as three supported publish paths:

- **A — Direct Graph API in-app.** Enabled only when the owner supplies a token (`dry_run_only=false`)
  *and* a publicly reachable media URL. The Graph API fetches `image_url` server-side, so a loopback
  URL is rejected (RUNBOOK section 5); the app must refuse to go live until the owner also names a public
  host for assets. No cloud inference is involved, so H1 is not breached by the user's own Instagram
  traffic — but no tunnel is built unless the owner later amends GUARDRAILS section 4.
- **B — Agent-assisted via the studio app.** Confirmed by owner (2026-11-24): Hermes drives the
  **studio app itself** (local UI/API, e.g. browser_exec) to run approved actions under the owner's
  supervision. It never drives instagram.com — browser automation of Instagram stays on the H2
  rejected list with no approval path.
- **C — Manual.** App exports the exact Graph payload + asset bundle; the owner posts by hand.

Default remains dry-run until the owner completes one of A/B/C.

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
| I1 | Scheduler jobs registered with `next_run_time=None` (paused) — cadence drafts never fire. **2026-11-29:** `/api/schedules` now reports this honestly (`next_run: null`, `blocked_by: ["job_registered_paused"]`, `will_run_automatically: false`); arming the jobs is decision C7 in `CTO_ASSESSMENT_AND_PLAN.md` section 9 and needs owner approval | `/health`, `scheduler.py::sync_jobs`, `scheduler.py::job_state` | C7 |
| I2 | Only 1/13 content items has a consistency score; that score is the fake `1.0` anchor | DB query, `content_service.py:330` | G15 / D5 |
| I3 | MILESTONES "Known data caveat" describes 6 rejected @0.0 rows that no longer exist | `docs/MILESTONES.md` section Known data caveat | Correct the doc in Phase 7 |

## How to change a decision

Reply with the ID and the new choice. Changes before the reversibility point are a one-line edit
here plus a commit; changes after it are scoped as a new kanban card.
