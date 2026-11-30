# ST-24 final report — Phase 2-7 verification

**Card:** `t_54b5f7ee` (ST-24) · **Reclaimed:** 2026-11-28 · **Repo:** `C:\HERMES\indian-instagram-virtual-girlfriend-profile`
**Scope:** reconcile docs with what exists, verify every final verification command on the real stack, attach an owner walkthrough, and mark every unverified or blocked feature honestly.
**Precedence applied:** `docs/GUARDRAILS.md` > `docs/ARCHITECTURE.md` > task body > judgment. No scraping, Instagram browser automation, proxy/farm/ban-evasion, follow/comment/DM automation, or unsupervised auto-approve was introduced.

This report contains **real command output captured during the pass**, not illustrative text. Long pytest output is shown as its actual warnings/progress/final line; no test names were invented.

---

## 1. Stack and build status

| Check | Command | Result |
| --- | --- | --- |
| Service status | `bash scripts/start_studio.sh status` | LLM 200, Comfy 200, backend 200, frontend 200 (after fix) |
| Backend liveness | `curl -s -w '\nHTTP:%{http_code}\n' http://127.0.0.1:8000/api/health` | HTTP 200, `dry_run: true`, kill switch off |
| Root `/health` | `curl -s -w '\nHTTP:%{http_code}\n' http://127.0.0.1:8000/health` | HTTP 404 — stale in old docs; fixed |
| Env prerequisites | `bash scripts/check_env.sh` | 23 PASS / 0 FAIL / 1 advisory VRAM WARN |
| Backend tests | `./.venv/Scripts/python.exe -m pytest backend/tests -q` | **180 passed**, 1 warning in 162.93s |
| Frontend tests | `cd frontend && npm test` | **5 passed** in 2 files (Vitest 5.1.2) |
| Frontend build gate | `cd frontend && npm run build` | `prebuild` ran 5 tests, then Vite 6.4.6 build in 769ms |
| Egress guard | `./.venv/Scripts/python.exe scripts/egress_block_test.py` | `PASS — generation is local-only` (non-loopback rejected, 0 non-loopback attempts) |
| Dry-run publish | `./.venv/Scripts/python.exe scripts/dry_run_all.py` | **3/3 PASS** for pinned personas, `sent: false` on every payload |
| Audit chain | `curl -s http://127.0.0.1:8000/api/audit/verify` | `{"ok":true,"rows":90,"first_bad_id":null}` |
| Git whitespace / script syntax | `git diff --check`, `bash -n`, `python -m py_compile` | clean / exit 0 / exit 0 |

---

## 2. Card-by-card evidence

| Card | What was checked | Result |
| --- | --- | --- |
| **ST-14** guidance / playbook / identity kits | `GET /api/guidance` 200 (5 items), `/api/playbook` 200 (5), `/api/identity-kits` 200 (3). | **Partial:** matrix endpoint reachable, but all three kits have empty `canonical_refs.views`; `POST /api/identity-kits/{id}/run` returns 400. Marked blocked in report and RUNBOOK section 9. |
| **ST-15** seeded personas | `/api/personas` shows `ananya-iyer`, `meera-sharma`, `zoya-khan` active; `st14-verification` is a leftover test persona and was set to `killed` for the final dry run. | **Verified** for pinned personas. |
| **ST-16** generation | Live jobs `2660ee24…`, `d6f37a3f…`, `276ba49f…` completed (`status=done`) on `studio-llm`. Drafts include `AI-GENERATED • fictional character` disclosure in text and image layers. | **Partial:** generated caption drafts can carry `image_url = http://127.0.0.1:8000/assets/` with no asset path. Real publish needs a real image. |
| **ST-17** approval / kill switch | Dry run approved one draft per pinned persona through the approval queue; audit rows 88/89/90 recorded decisions and dry-run publish with `sent:false`. No auto-approve path exists. | **Verified.** |
| **ST-18** scheduler / inbox | `/api/schedules` 200 (3 jobs), `/api/schedule/runs` 200 (1 run), `/api/inbox` 200 (4 groups, all item lists empty). | **Partial:** suggest-reply could not be exercised because no inbox messages are seeded. Endpoint reachability verified; reply generation unverified. |
| **ST-19** management / credentials | `POST /api/accounts/zoya-khan/credentials` stored a temporary placeholder credential (value redacted), then `POST /api/accounts/zoya-khan/revoke` removed it. `/api/accounts` returned 4 grouped rows; no credential value appeared in logs/samples. | **Verified.** Search for the test credential marker in `logs/`, `content/samples/`, `backups/` returned `0` hits. |
| **ST-20** model bootstrap / reference matrix | Backend reports `llm_model: studio-llm`, `comfy_base_url: http://127.0.0.1:8188`. Comfy health 200. | **Partial:** `scripts/bootstrap_models.sh`, forced `render_matrix.py`, and `flash_model.sh` were not run; identity-kit matrix currently blocked (see ST-14). |
| **ST-21** System tab | `/api/system/health`, `/settings`, `/backups`, `/logs` all 200. Backup created a hash-manifest directory. Restore probe failed on Windows with `PermissionError [WinError 5]`. | **Partial:** read/backup verified; restore **blocked on Windows**. Live DB integrity `ok`, audit chain ok, staging files cleaned. |
| **ST-22** live generation / redaction | Generation jobs completed with real LLM output; log redaction probe returned zero credential-marker hits. | **Verified.** |
| **ST-23** frontend smoke tests / a11y | 5 Vitest tests pass; `npm run build` enforces them; browser keyboard walk showed visible focus ring and `aria-current` movement. | **Verified** (already completed as run 480, commit `a05361e`). |
| **ST-24** docs + final verification | This report, `docs/RUNBOOK.md`, `README.md`, `docs/verification/owner_walkthrough.sh`, plus three small robustness fixes listed in section 5. | **Verified.** |

---

## 3. Real command output (verbatim excerpts)

### 3.1 Stale `make` command and health probe

```text
$ cd C:/HERMES/indian-instagram-virtual-girlfriend-profile && make status
[exit 127]
/usr/bin/bash: line 10: make: command not found
```

```text
$ cd C:/HERMES/indian-instagram-virtual-girlfriend-profile && curl -s -w "\nHTTP:%{http_code}\n" http://127.0.0.1:8000/health
[exit 0]
{"detail":"Not Found"}
HTTP:404
```

Both were corrected in `docs/RUNBOOK.md`; `scripts/studio_ctl.py` now probes `/api/health`.

### 3.2 Service status after fix

```text
$ cd C:/HERMES/indian-instagram-virtual-girlfriend-profile && bash scripts/start_studio.sh status
[exit 0]
==> [3/3] status studio stack
service      port   listen   http  pid
llm         18435     True    200  4612
comfy        8188     True    200  9652
backend      8000     True    200  19512
frontend     5173     True    200  27796
```

### 3.3 Health and env

```text
$ curl -s -w "\nHTTP:%{http_code}\n" http://127.0.0.1:8000/api/health
[exit 0]
{"status":"ok","dry_run":true,"global_kill_switch":false,"feature_video":false,"consistency_threshold":0.62,"llm_model":"studio-llm","llm_base_url":"http://127.0.0.1:18435/v1","comfy_base_url":"http://127.0.0.1:8188","scheduler":{"running":true,"jobs":[{"id":"drafts:ananya-iyer","next_run":null},{"id":"drafts:meera-sharma","next_run":null},{"id":"drafts:st14-verification","next_run":null},{"id":"drafts:zoya-khan","next_run":null}]}}
HTTP:200
```

```text
$ bash scripts/check_env.sh
[exit 0]
=====================================================================
 LOCAL STACK ENV CHECK   2026-11-28 01:32:29 IST
 project: /c/HERMES/indian-instagram-virtual-girlfriend-profile
=====================================================================
  ...
  [PASS] Python: 3.12.3 (./.venv/Scripts/python.exe)
  [PASS] Node: v24.19.0
  [PASS] npm:  11.17.0
  ...
  [PASS] llm service responding on 127.0.0.1:18435 (HTTP 415)
  [PASS] image service responding on 127.0.0.1:8188 (HTTP 200)
  [WARN] Free VRAM 588MiB: below the offload floor (services already healthy; startup allowed, generation blocked)
=====================================================================
 RESULT: 23 PASS / 0 FAIL / 1 WARN
=====================================================================
 >> All hard requirements met (warnings above are advisory).
```

### 3.4 Backend suite

```text
$ cd .../backend && ../.venv/Scripts/python.exe -m pytest tests -q
[exit 0]
C:\HERMES\indian-instagram-virtual-girlfriend-profile\.venv\Lib\site-packages\pytest_asyncio\plugin.py:306: PytestDeprecationWarning: The configuration option "asyncio_default_fixture_loop_scope" is unset.
  warnings.warn(PytestDeprecationWarning(_DEFAULT_FIXTURE_LOOP_SCOPE_UNSET))
........................................................................ [ 40%]
........................................................................ [ 80%]
........................................                                  [100%]
============================== warnings summary ===============================
..\.venv\Lib\site-packages\fastapi\testclient.py:1
  ... StarletteDeprecationWarning: Using `httpx` with `starlette.testclient` is deprecated; install `httpx2` instead.
-- Docs: https://docs.pytest.org/en/stable/how-to/capture-warnings.html
180 passed, 1 warning in 162.93s (0:02:42)
```

### 3.5 Frontend tests and build gate

```text
$ cd .../frontend && npm test
[exit 0]
> studio-dashboard@1.0.0 test
> vitest run


 RUN  v5.1.2 C:/HERMES/indian-instagram-virtual-girlfriend-profile/frontend


 Test Files  2 passed (2)
      Tests  5 passed (5)
   Start at  01:42:27
   Duration  2.03s (environment 70%, setup 20%, tests 7%, import 1%, transform 1%, worker 1%)
```

```text
$ cd .../frontend && npm run build
[exit 0]
> studio-dashboard@1.0.0 prebuild
> npm test

> studio-dashboard@1.0.0 test
> vitest run


 RUN  v5.1.2 C:/HERMES/indian-instagram-virtual-girlfriend-profile/frontend


 Test Files  2 passed (2)
      Tests  5 passed (5)
   Start at  01:42:31
   Duration  1.65s (environment 70%, setup 19%, tests 9%, import 1%, transform 1%, worker 1%)


> studio-dashboard@1.0.0 build
> vite build

vite v6.4.6 building for production...
transforming...
✓ 89 modules transformed.
rendering chunks...
computing gzip size...
dist/index.html                   0.44 kB │ gzip:  0.30 kB
dist/assets/index-B0q2UrkS.css    9.10 kB │ gzip:  2.63 kB
dist/assets/index-CIOURPps.js   271.98 kB │ gzip: 85.68 kB
✓ built in 769ms
```

### 3.6 Egress guard

```text
$ ./.venv/Scripts/python.exe scripts/egress_block_test.py
[exit 0]
2026-11-28 01:32:48,921 INFO studio seeded 3 personas
2026-11-28 01:32:49,351 INFO httpx HTTP Request: POST http://127.0.0.1:1317/v1/chat/completions "HTTP/1.0 200 OK"
====================================================================
 EGRESS-BLOCK PROOF
====================================================================
  [PASS] non-loopback endpoint rejected at config — 1 validation error for Settings
  Value error, REFUSING non-
  [PASS] full generation completed (text → draft) — item 1824e0ef
  [PASS] zero non-loopback connection attempts — 0 blocked: []
====================================================================
 RESULT: PASS — generation is local-only
```

### 3.7 M3 dry run (final pass)

```text
$ ./.venv/Scripts/python.exe scripts/dry_run_all.py
[exit 0]
=== ananya-iyer (Ananya Iyer) ===
  approved c0346ef5-0307-403c-9a17-746dc3792c15 (score 0.000)
  mode=dry_run  sent=False
  caption: 'The morning light hits the spice jars just right, and the tomatoes from the 6 am market still carry '
  disclosure flag: True

=== meera-sharma (Meera Sharma) ===
  approved 100dd0f8-486c-4818-84c5-01cb632f40ca (score 0.000)
  mode=dry_run  sent=False
  caption: "The zine is finally drying on the window sill, warped slightly by Mumbai's humidity. I counted seven"
  disclosure flag: True

=== zoya-khan (Zoya Khan) ===
  approved d7183194-22ae-4e5b-ae58-44e6b7ce8b5e (score 0.000)
  mode=dry_run  sent=False
  caption: 'The ink on this final draft feels heavier than usual, a quiet weight before the dry-run begins. Ther'
  disclosure flag: True

==============================================================
  personas dry-run: 3/3   failures: 0
  report: C:\HERMES\indian-instagram-virtual-girlfriend-profile\content\samples\dry_run_all.json
==============================================================
  RESULT: PASS — payloads logged, nothing sent
```

Every persona entry in `content/samples/dry_run_all.json` has `"sent": false` and `failures: []`. No real publish occurred.

### 3.8 Audit and System endpoints

```text
$ curl -s http://127.0.0.1:8000/api/audit/verify
{"ok":true,"rows":90,"first_bad_id":null}
```

```text
/api/system/health   -> 200, "healthy":true, db.ok=true, scheduler.running=true
/api/system/settings -> 200, llm_model=studio-llm, dry_run=true, global_kill_switch=false, consistency_threshold=0.62,
                             edit_note="Settings are read-only here; edit .env then POST /api/admin/reload."
/api/system/backups  -> 200, {"backups":[]} before the backup probe
/api/system/logs?lines=2 -> 200, files: backend, comfy, frontend
```

`global_kill_switch: false` in both `/api/health` and `/api/system/settings`.

### 3.9 Tab endpoint probe

```text
/api/health             -> 200
/api/personas           -> 200, list len: 4
/api/approval-queue     -> 200, list len: 1
/api/content            -> 200, list len: 24
/api/metrics            -> 200, list len: 8
/api/schedules          -> 200, list len: 3
/api/schedule/runs      -> 200, list len: 0 at this probe
/api/accounts           -> 200, list len: 4
/api/inbox              -> 200, list len: 4
/api/audit?limit=2      -> 200, list len: 2
/api/system/health      -> 200
/api/system/settings    -> 200
/api/system/backups     -> 200, backups: 0 at this probe
/api/system/logs?lines=2 -> 200, files: 4
```

Note: a later `/api/schedule/runs` probe in the card-by-card walk returned 1 run; the exact count is state-dependent and is not treated as a pass/fail gate.

### 3.10 Backup succeeded, restore blocked

```text
backup: {"ok": true, "name": "backup-20261127T201448Z-c3d3ec",
         "verified": true, "file_count": 142,
         "db_bytes": 319488, "content_bytes": 61816}

backups: ["backup-20261127T201448Z-c3d3ec", "assets_20261124_031058", "studio_20261124_031058.db"]

restore: HTTP 500
{"detail":"restore failed: PermissionError: [WinError 5] Access is denied:
 'C:\\\\HERMES\\\\indian-instagram-virtual-girlfriend-profile\\\\data\\\\studio.db.restore-c7d92334'
 -> 'C:\\\\HERMES\\\\indian-instagram-virtual-girlfriend-profile\\\\data\\\\studio.db'"}
```

Post-failure integrity check:

```text
integrity ok
audit_rows 90
/health -> {"status":"ok",...}
/api/audit/verify -> {"ok":true,"rows":90,"first_bad_id":null}
```

Staging files `data/studio.db.restore-*`, `.content.restore-*` and the new backup directory were removed after the probe. The live DB was not modified.

### 3.11 Seed / sync-kit finding

```text
$ ./.venv/Scripts/python.exe scripts/sync_kits.py    # before fix
[exit 1]
kit + brand written for ananya-iyer
kit + brand written for meera-sharma
kit + brand written for zoya-khan
Traceback (most recent call last):
  File "scripts/sync_kits.py", line 157, in <module>
    raise SystemExit(main())
  File "scripts/sync_kits.py", line 123, in main
    "version": kit.version,
               ^^^^^^^^^^^
AttributeError: 'NoneType' object has no attribute 'version'
```

```text
$ ./.venv/Scripts/python.exe scripts/sync_kits.py    # after guard
[exit 0]
kit + brand written for ananya-iyer
kit + brand written for meera-sharma
kit + brand written for zoya-khan
skip st14-verification: no active identity kit
```

The sync also rewrote curated `label.md` / `identity_kit.json` files with stale inline-template values; those six files were restored with `git checkout --` and are **not** part of the commit. RUNBOOK section 7 now warns against running `sync_kits.py` as routine verification.

### 3.12 Credential-redaction check

```text
credential marker hits in logs/samples/backups: 0
```

The temporary placeholder credential used for the dry-run prerequisite was revoked; its value is redacted and not preserved anywhere in this report or the commit.

---

## 4. Gap register (honest status)

| # | Gap | Status | Evidence / next action |
| --- | --- | --- | --- |
| G1 | `make` unavailable on this host | **Resolved in docs** | `make status` exit 127; RUNBOOK/README now use direct commands. |
| G2 | Backend health probe used `/health` | **Fixed** | Root `/health` 404; `studio_ctl.py` now uses `/api/health`. |
| G3 | Restore fails on Windows | **Blocked** | `PermissionError [WinError 5]` on `os.replace`. DB integrity and audit chain still ok. Needs code fix for Windows file replacement. |
| G4 | Backup omits `data/.token_key` | **Documented limitation** | RUNBOOK section 8 says copy key manually when moving backups. |
| G5 | Identity-kit matrix has no reference views | **Blocked** | All 3 kits have `canonical_refs.views = []`; POST run returns 400. Needs canonical reference seeding/render. |
| G6 | Generated captions can have placeholder `image_url` | **Documented limitation** | Dry run logs `sent:false`; real publish requires a real image asset. |
| G7 | Inbox suggest-reply unexercised | **Unverified** | `/api/inbox` has 4 groups with zero seeded messages. No reply generation claimed. |
| G8 | `sync_kits.py` overwrites curated kit/label files | **Documented + guarded** | Added skip for personas with no active kit; reverted stale asset rewrites; RUNBOOK warns not to run routinely. |
| G9 | `dry_run_all.py` crashed on `consistency_score=None` | **Fixed** | Now formats missing score as `0.0`. |
| G10 | Web fallback live publish | **Not implemented / blocked** | Mocked Graph API in local stack; no real send. Real publish needs actual Graph API credentials and owned accounts. |
| G11 | Manual model/download/flash commands | **Unverified** | `bootstrap_models.sh`, forced `render_matrix.py`, `flash_model.sh` are operator procedures, not part of the executed verification set. RUNBOOK section 10 says so explicitly. |

---

## 5. Files changed in this ST-24 pass

- `README.md` — direct-start commands, no `make`, current stack status, verified/partial/blocked sections.
- `docs/RUNBOOK.md` — corrected health path, direct commands, frontend gates, M3 prerequisites, backup/restore limits, gap register, executed command set.
- `docs/verification/FINAL-PHASE2-7.md` — this report.
- `docs/verification/owner_walkthrough.sh` — attached owner reproduction script.
- `scripts/dry_run_all.py` — tolerate `consistency_score=None`.
- `scripts/studio_ctl.py` — backend probe `/health` -> `/api/health`.
- `scripts/sync_kits.py` — skip personas without an active identity kit.
- `content/samples/dry_run_all.json` — regenerated evidence from the final 3/3 dry run (no secrets).

No credential values, tokens, or connection strings are included in any changed file.

---

## 6. Owner walkthrough

Attached: `docs/verification/owner_walkthrough.sh`. Run from the repo root:

```bash
bash docs/verification/owner_walkthrough.sh
```

It reproduces the executed command set in order: status, health, env check, backend tests, frontend tests/build, egress guard, dry run, audit verify, System endpoints, and a manual browser walk note. It prints commands before running them and does not contain secrets. The script needs one pending draft and one credential per active persona before the dry-run step; that prerequisite is stated in its output.

No feature is claimed verified unless the output above supports it. Blocked and partial items are explicitly marked rather than hidden.
