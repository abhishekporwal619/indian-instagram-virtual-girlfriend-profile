# Local Instagram Studio

Local-first studio for drafting, reviewing, and scheduling AI-generated Instagram content for owned Business/Creator accounts. All publishing and platform interaction go through the official Instagram Graph API with per-account tokens; no scraping, private/mobile API reverse engineering, browser automation of Instagram, proxy rotation, account farming, or follow/comment/DM automation is implemented.

## Current stack status (verified 2026-11-28)

| Service | Address | Status |
| --- | --- | --- |
| LLM (`llama-server`, `studio-llm`) | `http://127.0.0.1:18435` | healthy, 200 on `/health` |
| ComfyUI | `http://127.0.0.1:8188` | healthy, 200 |
| Backend (FastAPI) | `http://127.0.0.1:8000` | healthy, 200 on `/api/health` |
| Frontend (Vite) | `http://127.0.0.1:5173` | healthy, 200 |
| Database | `data/studio.db` | SQLite, integrity check ok |
| Dry run | enabled | `STUDIO_DRY_RUN=true` in `backend/.env` |
| Web fallback live publish | blocked | mocked Graph API in local stack; no real send |
| Backup / restore | backup ok, restore fixed on Windows | staging + retry + integrity/chain proof; see `docs/RUNBOOK.md` section 8 |

## Verified state (2026-11-29 probe, corrections to earlier claims)

This section is the probe result, not a summary of intent. Where it contradicts an
earlier sentence in this README, this section wins until the earlier text is dated-edited.

- **Publishing is dry-run only.** `STUDIO_DRY_RUN=true`; the Graph API client is mocked and
  there is no real send. Anything in the UI that looks like a publish is a local state change.
- **No timer has ever fired.** Every scheduler job is registered with `next_run_time=None`,
  which APScheduler treats as *paused*. `/api/schedules` now reports this honestly
  (`next_run: null`, `will_run_automatically: false`, `blocked_by: ["job_registered_paused"]`)
  and keeps the locally computed slot as a separate `projected_slot`. Armed jobs are counted
  separately (`scheduler.armed_jobs`, `scheduler.will_fire`); today it reads
  "0 of 3 jobs armed — nothing will fire". Arming the jobs is decision C7 in
  `docs/CTO_ASSESSMENT_AND_PLAN.md` section 9 and needs owner approval.
- **The job worker is observable and cannot die.** `/api/health` and `/api/system/health`
  report `worker.alive` / `queued_approx`. A database error while recording a job's status is
  logged and skipped instead of killing the consumer thread (which would silently leave every
  later job `queued`).
- **Consistency scores are unmeasured, not 1.0.** No persona has a canonical reference sheet,
  so `consistency_score` is `null` with `detail.consistency = "unscored_no_reference"`;
  `/api/metrics` reports `consistency_samples: 0` and `consistency_mean: null`. The four
  historical `1.0` anchors were annotated to `null` (audited as `metrics_correction`).
- **The guardrail toggle is now content-policy only.** OFF bypasses the narrative content gate
  and the approval queue. The NSFW safety filter, AI label/C2PA disclosure and the global and
  persona kill switches are always on (`docs/GUARDRAILS.md` section 4a).
- **One command to check all of the above:** `bash scripts/verify_all.sh`
  (env check, pytest, frontend tests, frontend build, egress proof, health probe).

After changing backend or frontend source, restart the running stack — a stale process keeps
serving the old payload: `PYTHONPATH=. .venv/Scripts/python.exe scripts/studio_ctl.py restart backend frontend`.

## Desktop app

Double-click **`AI Instagram Studio.lnk`** on the Windows Desktop (or `desktop/AI Instagram Studio.cmd` in the repo). It starts the local stack if needed and opens the existing UI in a dedicated Edge/Chrome app window. Use `desktop/Stop AI Instagram Studio.cmd` to stop the services. Details: `desktop/README.md`.

In the app's **Schedule** tab, choose:

- **Manual** — nothing runs on a timer; you trigger every draft pass.
- **Assisted** — the scheduler is *allowed* to fire each persona's cadence. It does not fire
  yet: jobs are registered paused (see "Verified state" above).

Both modes require your explicit approval before publishing. There is no unattended-publish mode, and the desktop window does not automate instagram.com.

## Quick start

This host has **no `make`**. Use the direct script commands:

```bash
bash scripts/check_env.sh
bash scripts/start_studio.sh            # LLM -> Comfy -> backend -> frontend
bash scripts/start_studio.sh status
```

Open `http://127.0.0.1:5173` and use the Studio sections nav. Settings shown in **System** are read-only; edit `backend/.env`, then POST `/api/admin/reload`.

On hosts with `make`, these still work:

```bash
make env-check
make start
make status
make stop
```

Manual service commands and prerequisites are in `docs/RUNBOOK.md`.

## Tests and build gates

```bash
./.venv/Scripts/python.exe -m pytest backend/tests -q   # 256 passed
cd frontend && npm test                                 # 11 Vitest tests (2 files)
cd frontend && npm run build                            # prebuild runs npm test, then Vite build
```

`npm run build` is a real gate (`prebuild: npm test`). Frontend tests mock `api.js` and `JobMonitor.jsx`; they make no network or DB calls.

## Configuration

`backend/.env` keys (names only; never commit or print values):

```text
STUDIO_LLM_BASE_URL
STUDIO_LLM_MODEL
STUDIO_LLM_API_KEY
STUDIO_COMFY_BASE_URL
STUDIO_DRY_RUN
```

The LLM key file is `data/.studio_llm_key`. Credential tokens are encrypted in the DB with `data/.token_key`; the backup endpoint does **not** include that key, so copy it separately when moving a backup to another machine.

## What is verified / not verified

- **Verified:** seeded personas, live LLM generation jobs, approval queue + dry-run publish for three pinned personas, scheduler/inbox endpoints, audit hash chain, backend suite, frontend tests/build, egress guard, browser keyboard/a11y walk, canonical reference import (4 sheets × 3 personas) and 36-shot InsightFace matrix (12/12 each, `matrix_pass: true`), scratch-DB restore with a simulated WinError 5.
- **Partial:** generated caption drafts may have a placeholder image URL; live Graph publishing still needs a real per-account token and a public image host.
- **Not implemented:** real web fallback live publishing, chat companion/memory/voice (see `docs/COMPANION_POLICY.md`), scraping, browser automation of Instagram, unsupervised auto-approve.

Full evidence, gap register, and owner walkthrough: `docs/verification/FINAL-PHASE2-7.md` and `docs/verification/owner_walkthrough.sh`.

## Repo layout

- `backend/` — FastAPI backend, services, tests
- `frontend/` — React/Vite dashboard, Vitest smoke tests
- `desktop/` — Windows launcher, stop script, and usage notes
- `scripts/` — start/stop/status, seed, egress guard, dry-run-all, model helpers
- `data/` — SQLite DB, token/key files, timestamped backups
- `content/` — generated drafts, captions, media, and `samples/dry_run_all.json`
- `assets/` — persona reference images and generated media
- `docs/` — architecture, guardrails, plan, runbook, verification report
