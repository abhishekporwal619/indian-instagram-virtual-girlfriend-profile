# Baseline freeze — 2026-11-24 (Phase 0 of docs/APP_INTEGRATION_PLAN.md)

Purpose: immutable record of the repo/stack state before consolidation begins, so every later
phase can be diffed against it and rolled back to a known-good point.

## Repo

- Commit: `bdf4a37e64b2f08034a9f843f139eaa95545a32c` (HEAD at freeze)
- New in this commit: `docs/APP_INTEGRATION_PLAN.md`, `docs/verification/baseline-2026-11-24/*`
- Working tree otherwise clean.

## Services (live probe)

```
service      port   listen   http  pid
llm         18435     True    200  22552
comfy        8188     True    200  20196
backend      8000     True    200  16600
frontend     5173     True    200  2688
```

`/health`:

```json
{"status":"ok","dry_run":true,"global_kill_switch":false,"feature_video":false,
 "consistency_threshold":0.62,"llm_model":"studio-llm",
 "llm_base_url":"http://127.0.0.1:18435/v1","comfy_base_url":"http://127.0.0.1:8188",
 "scheduler":{"running":true,"jobs":[
   {"id":"drafts:ananya-iyer","next_run":null},
   {"id":"drafts:meera-sharma","next_run":null},
   {"id":"drafts:zoya-khan","next_run":null}]}}
```

Note: `next_run: null` for all three scheduler jobs — APScheduler was started with
`next_run_time=None`, so cadence jobs are registered but not scheduled. Tracked as part of
Phase 4 (Schedule surface).

## Tests

- Backend: `../.venv/Scripts/python.exe -m pytest tests -q` → **138 passed**, 1 warning, 155.73 s.
- Frontend: `npm run build` → **clean** (87 modules, dist JS 234.08 kB / gzip 76.40 kB).
- No frontend test runner exists yet (plan G14).
- Node v24.19.0, npm 11.17.0.

## Data snapshot

- `data/studio.db` sha256: `ba5491f144d1865d08a3d9205510b5bee6d1057ede259a8b2aba91f57557373c`
  (see `studio.db.sha256`; listing in `data-listing.txt`)
- Counts: persona 3 · identitykit 3 · contentitem 13 · approvalqueue 12 · accountcredential 2 ·
  auditlog 31 · systemstate 0.
- Content by kind/status: caption approved 4 / draft 1 / rejected 2; image approved 5 / draft 1.
- Audit actions: approve 9 · queue 7 · generate 7 · dryrun_publish 2 · credential_store 2 ·
  safety 1 · reject 1 · label 1 · gate_rejected 1.
- `/audit/verify` → `{"ok":true,"rows":31,"first_bad_id":null}`.

### Known data caveat (verified live, supersedes MILESTONES wording)

MILESTONES.md still describes "6 rejected items with consistency_score = 0.0" dragging the mean to
0.708. The current DB does **not** contain those rows. Actual state:

- 12 of 13 content items have `consistency_score = NULL`.
- The only scored item is an approved image with score `1.0` — produced by the no-reference
  fallback at `content_service.py:330` (`last_score = 1.0  # no reference yet — first-run anchor`).
- `/metrics` therefore reports `consistency_mean = 1.0`, `min = 1.0` from a single sample, with no
  `n=`. This is misleading and is tracked as plan item **G15 / decision D5**.

## Rollback point

`git revert` of the plan+baseline commit, or `git checkout bdf4a37 -- .` restores the pre-plan tree.
DB restore: `backups/studio_20261124_031058.db` (prior timestamped backup) or re-run
`scripts/backup_studio.py` before any Phase 2 migration.
