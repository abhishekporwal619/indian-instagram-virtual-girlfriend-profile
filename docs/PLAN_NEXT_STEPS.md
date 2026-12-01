# Next Steps Plan — Local Instagram Studio

Decisions locked (owner):
- Browser lane mechanism: **OS-level virtual mouse + keyboard** (`pyautogui`/`pynput`) driving the user's own browser window.
- Safety boundary: **browser automation allowed for the personal account only**, **approval-per-post**, **never unattended**. Overrides the `local-instagram-studio` skill's "Graph API only" line.

Current state (verified 2026-12-01, post-execution): branch `master` (canonical, reconciled), tree clean; backend `425 passed`, frontend `53 passed`, `npm run build` clean; services up on `:8000`/`:5173`/`:8188`; browser lane + deps installed; 1 worktree (main).
Deviation from the plan snapshot below: Phase 0 step 5's "identity+pairing in one commit, guidance dedupe in a second" shipped as **two** commits (`e596e43` accounts/identity + pairing, `5c2b2dd` P1-1/P2-3) rather than three.
Branch reconciliation (2026-12-01): `master` and `phase0/freeze-and-honest` had diverged — a rebase split the SHAs, so 45 of master's 46 "unique" commits were patch-duplicates already present on phase0, and master's only real extra was ~700 MB of tracked model binaries (now gitignored; the weights remain on disk). Per owner decision, **`master` is canonical**: it was advanced to the complete (phase0) tip, which is now checked out. The pre-reconcile master is preserved at tag `reconcile/old-master-56b7e87`; `phase0/freeze-and-honest` is kept as a redundant safety ref.

---

## Phase 0 — Verify & commit (do first)
1. `cd backend && PYTHONPATH=. ../.venv/Scripts/python -m pytest -q` — fix any failures.
2. `cd frontend && npm test` then `npm run build` (prebuild re-runs tests).
3. Restart backend + frontend so the new code is served.
4. Smoke-test: identity matrix cert; live-mode gate returns 400 without credential; pairing detail → unpair restores caption.
5. Commit logical commits: identity/accounts+model-hash & pairing reversibility (`e596e43`), guidance dedupe + P1-1 (`5c2b2dd`). *(Plan said 3 commits; shipped as 2 — see deviation note.)*
6. `git worktree remove` the 3 stale worktrees — **done**; the merged `work/*` branches were also deleted during the reconcile (they were fully merged into HEAD).

## Phase 1 — Browser publishing lane (pyautogui/pynput, Windows) — **DONE**
Brittleness caveat: OS-level input has **no DOM access**, so success is proven by screenshot evidence only, and coordinate calibration must be redone if the browser/window layout changes.

- `backend/app/services/browser_publish.py` ✅
  - `BrowserPublisher`: locate + focus the browser window by title, record its rect (pygetwindow).
  - `FAILSAFE=True`, `pynput` panic-listener on Esc, global kill-switch.
  - `publish_reel(...)`: clicks/keystrokes from `data/browser_calibration.json` (element offsets), sets caption via clipboard paste, selects image via file-open dialog path.
  - `CalibrationSession`: interactive calibration recording mouse clicks relative to window.
- `backend/app/api/browser.py` ✅: `GET/POST /browser/calibration`, `POST /browser/calibrate/interactive`, `GET/POST /browser/window/find`, `/browser/window/activate`, `POST /browser/publish`; wired into `main.py`.
- Guardrails: `dry_run` mode; per-item `content_id` must be `staged`; window title configurable; failsafe on (0,0); no follow/comment/DM/scrape endpoints.
- `backend/tests/test_browser_publish.py` ✅ (mock driver): calibration round-trip; click/type/hotkey calls; dry-run publish; window find; session singleton.
- Deps: `pip install pyautogui pynput pygetwindow pillow` ✅ (Windows).
- `data/browser_calibration.json` ✅ — default calibration points.
- Frontend `BrowserCalibration.jsx` ✅: view/edit calibration points, find/activate window, start interactive calibration. Integrated into Publish page.
- Frontend `api.js` ✅: added `browserCalibration`, `browserUpdateCalibration`, `browserCalibrate`, `browserFindWindow`, `browserActivateWindow`, `browserPublish`.

## Phase 2 — Audit follow-ups (`docs/AUDIT_DASHBOARD_20261130.md`) — **DONE**
- Batch-approve (≤10) requires confirmation ✅ (P0-1)
- LLM `415` shown green → fix status mapping ✅ (P0-2)
- KPI key leakage in UI ✅ (P0-3)
- Verify "12/12 certified" reflects real `identitykit.model_hash` state ✅ (P1-1) — combined status shows "matrix certified · not pinned to a checkpoint" when hash missing
- Light-theme contrast pass ✅ (P2-1)
- Guidance dedupe + severity ordering ✅ (P2-3) — backend groups by (scope,title) with count, frontend displays count

## Phase 3 — Optional
- Unstick `realistic-v2` job (stuck `queue_running`) or re-render Ananya (weakest realism ~5.5/10).

## Order / dependencies
Phase 0 first (unblocks commit). Phase 1 after Phase 0 (same tree, needs deps install approval). Phase 2 after Phase 0 (touches same files). Phase 3 independent.