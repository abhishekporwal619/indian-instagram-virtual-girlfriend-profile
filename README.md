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
| Backup / restore | backup ok, restore blocked on Windows | see `docs/RUNBOOK.md` §8 |

## Desktop app

Double-click **`AI Instagram Studio.lnk`** on the Windows Desktop (or `desktop/AI Instagram Studio.cmd` in the repo). It starts the local stack if needed and opens the existing UI in a dedicated Edge/Chrome app window. Use `desktop/Stop AI Instagram Studio.cmd` to stop the services. Details: `desktop/README.md`.

In the app's **Schedule** tab, choose:

- **Manual** — nothing runs on a timer; you trigger every draft pass.
- **Assisted** — drafts are generated on each persona's configured cadence.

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
./.venv/Scripts/python.exe -m pytest backend/tests -q   # 184 passed
cd frontend && npm test                                 # 6 Vitest smoke tests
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

- **Verified:** seeded personas, live LLM generation jobs, approval queue + dry-run publish for three pinned personas, scheduler/inbox endpoints, audit hash chain, backend suite, frontend tests/build, egress guard, browser keyboard/a11y walk.
- **Partial:** identity-kit matrix endpoint is reachable but seed kits have no `canonical_refs.views`; generated caption drafts may have a placeholder image URL.
- **Blocked on Windows:** `/api/system/restore` fails at the DB file replace step with `PermissionError [WinError 5]`; live DB was unaffected and staging files were cleaned after the probe.
- **Not implemented:** real web fallback live publishing, scraping, browser automation of Instagram, unsupervised auto-approve.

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
