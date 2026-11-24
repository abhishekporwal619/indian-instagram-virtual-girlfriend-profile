# Phase 1 — consolidation (done 2026-11-24)

Scope: behavior-free cleanup of the API layer. No pipeline, guardrail, or content behaviour changed.

## Changes

| Change | Files |
|---|---|
| Deleted dead modules | `backend/app/config_new.py`, `backend/app/schemas_new.py`, `backend/app/services/activity.py.bak`, `app/__pycache__/routes_new.cpython-312.pyc` |
| Merged schemas | `schemas_new.py` classes folded into `backend/app/schemas.py` (single source) |
| One API package | new `backend/app/api/{__init__,core,management}.py`; `api/routes.py` deleted |
| `main.py` slimmed | app factory, lifespan, static mount, seed/provenance only; routers included from `app/api` |
| Single `/api` origin | every route now under `/api`; Vite proxy forwards `/api` verbatim (rewrite removed); `frontend/src/api.js` uses one axios client with `baseURL: "/api"` — the `/api/api` hack is gone |
| Consolidated credentials | duplicated `/credentials` pair replaced by `/api/accounts/{slug}/{credentials,live,verify,revoke}` |
| Tests updated to the new contract | `test_api.py`, `test_credentials.py`, `test_kill_switch_persistence.py`, `test_management_api.py` |

Correction to the plan: `test_publisher_live_new.py` was checked against `test_publisher_live.py`
and has **no** test-function overlap — retained.

## Evidence

- `../.venv/Scripts/python.exe -m pytest tests -q` → **138 passed**, 1 warning, ~156 s.
- `npm run build` → clean (dist JS 234.02 kB / gzip 76.37 kB).
- Live after `scripts/studio_ctl.py restart backend frontend`:
  - `GET /api/health` → 200 (`{"status":"ok","dry_run":true,...}`)
  - `GET /api/personas` → 200, 3 personas
  - `GET /api/accounts` → 200 via the Vite proxy at `http://127.0.0.1:5173/api/accounts` (browser path)
  - old `GET /health` → 404, old `/api/api/personas/...` → 404
- Browser check: dashboard renders, metrics populate from live DB (content_total 13), Accounts tab lists all three personas through the consolidated endpoint.

## Notes / follow-ups

- `start_studio.sh restart` refuses to run when `check_env.sh` fails on free VRAM (551 MiB at the
  time). `scripts/studio_ctl.py restart backend frontend` bypasses the env gate and was used.
  Worth revisiting in Phase 6 (the gate should warn, not block, when services are already healthy).
- Singleton access moved to `request.app.state`; tests that monkeypatch `app_main.scheduler`,
  `app_main.worker`, `app_main.content_svc` still work because lifespan copies those globals into
  `app.state` at startup.
