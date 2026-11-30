# Next Steps Plan — Local Instagram Studio

Decisions locked (owner):
- Browser lane mechanism: **OS-level virtual mouse + keyboard** (`pyautogui`/`pynput`) driving the user's own browser window.
- Safety boundary: **browser automation allowed for the personal account only**, **approval-per-post**, **never unattended**. Overrides the `local-instagram-studio` skill's "Graph API only" line.

Current state (verified): HEAD `dc1fa97`; 13 modified files + `model_identity.py` (288 insertions, untested); services up on `:8000`/`:5173`/`:8188`; no browser-lane code or deps; `STUDIO_PIN` unset; 3 stale worktrees.

---

## Phase 0 — Verify & commit (do first)
1. `cd backend && PYTHONPATH=. ../.venv/Scripts/python -m pytest -q` — fix any failures.
2. `cd frontend && npm test` then `npm run build` (prebuild re-runs tests).
3. Restart backend + frontend so the new code is served.
4. Smoke-test: identity matrix cert; live-mode gate returns 400 without credential; pairing detail → unpair restores caption.
5. Commit in 3 logical commits: identity/accounts+model-hash, pairing reversibility, guidance dedupe.
6. `git worktree remove` the 3 stale worktrees.

## Phase 1 — Browser publishing lane (pyautogui/pynput, Windows)
Brittleness caveat: OS-level input has **no DOM access**, so success is proven by screenshot evidence only, and coordinate calibration must be redone if the browser/window layout changes.

- `backend/app/services/browser_publish.py`
  - `FocusGuard` (pygetwindow): locate + focus the browser window by title, record its rect.
  - `InputDriver` (pyautogui): `FAILSAFE=True`, `pynput` panic-listener on Esc, global kill-switch.
  - `staging_macro(content_item)`: clicks/keystrokes from `data/browser_calibration.json` (element offsets), sets caption via clipboard paste, selects image via file-open dialog path. **Stops before the final Share click.**
  - `confirm_and_share(nonce)`: single-use nonce → click Share → screenshot → save evidence PNG to `data/browser_evidence/`.
- `backend/app/api/browser.py`: `POST /browser/session/start`, `/prepare/{content_id}`, `/confirm/{content_id}`, `/abort`, `GET /status`; wire into `main.py`.
- Guardrails: `STUDIO_BROWSER_ENABLED` default off; require `STUDIO_PIN` set; per-item nonce that expires; drain/abort leaves nothing published; no follow/comment/DM/scrape endpoints; screenshot baseline before taking over + countdown so the user can abort.
- `backend/tests/test_browser_publish.py` (mock driver): confirm-without-nonce rejected; abort publishes nothing; disabled flag blocks; expired nonce rejected.
- Deps: `pip install pyautogui pynput pygetwindow pillow` (Windows).
- `docs/BROWSER_LANE.md` — runbook + calibration steps.
- Frontend "Publish in browser" panel: start session → countdown → preview staged screenshot + caption → Confirm & Share (nonce) → Abort.

## Phase 2 — Audit follow-ups (`docs/AUDIT_DASHBOARD_20261130.md`)
- Batch-approve (≤10) requires confirmation.
- LLM `415` shown green → fix status mapping.
- KPI key leakage in UI.
- Verify "12/12 certified" reflects real `identitykit.model_hash` state.
- Light-theme contrast pass.

## Phase 3 — Optional
- Unstick `realistic-v2` job (stuck `queue_running`) or re-render Ananya (weakest realism ~5.5/10).

## Order / dependencies
Phase 0 first (unblocks commit). Phase 1 after Phase 0 (same tree, needs deps install approval). Phase 2 after Phase 0 (touches same files). Phase 3 independent.