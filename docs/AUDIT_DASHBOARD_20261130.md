# Dashboard audit — AI Instagram Studio (frontend + API wiring)

**Date:** 2026-11-30 · **Auditor:** Hermes (adversarial review, live app)
**Surface:** `frontend/src/App.jsx` (1690 LOC), `Management.jsx`, `ReviewDrawer.jsx`, `api.js`, `styles.css`
vs `backend/app/api/*.py` and the live SQLite DB (`data/studio.db`).
**Live state at audit time:** dev server `:5173` (vite), API `:8000`, LLM `:18435/v1` (`studio-llm`, llama.cpp, 415 on `/`), ComfyUI `:8188`, `dry_run=true`, kill switch off, scheduler armed (3 jobs), 100 content items, 76 pending approvals, 415 audit rows.

Method: full DOM/text capture of all 17 tabs, programmatic contrast/a11y/overflow pass in the live page, cross-checks of every headline number against SQLite and the REST API, and source reading of each control that can mutate state.
Screenshots after the first capture came back black (the local Chromium tab was torn down and `Page.captureScreenshot` returned an unpainted surface), so **visual review is limited to the Overview capture**; everything else is DOM/text + CSS-metric evidence. That limit is stated per finding where it matters.

---

## 1. Verdict

The dashboard is honest about the big things (dry-run banner, AI disclosure on every persona, kill switches, "no unattended publish" copy) and the numbers it shows are real — I reconciled `100 / 0 / 2 / 76 / 415` against the DB and they match. What it is **not** is safe at the margins: the single human gate (approval) can be bypassed with two clicks and no confirmation, the health panel paints a failing dependency green, the KPI row leaks internal key names, and Identity asserts "certified" on a kit that has no model hash. Nothing here publishes without a human; several things here let a human approve without looking.

Severity: **S1** = breaks a stated invariant or shows false state · **S2** = materially misleading · **S3** = craft/a11y/usability · **S4** = nit.

---

## 2. Findings

### S1-1 · Batch approve of ≤10 items skips confirmation entirely
`frontend/src/App.jsx:339-366`

```js
if (nonExpiredCount > 10) { setConfirmPreview(...); setShowConfirmDialog(true); return; }
// Small batches proceed directly
await batch(selectedIds, decision);
```

`Select all` (line 330-333) selects every non-expired row — 76 today. Any batch of **10 or fewer executes on one click**, including "Batch approve". The 10-item threshold is arbitrary and undocumented in the UI; the confirmation dialog is the only place the reviewer sees *what* they are approving. H4 ("human approval row") survives literally, but the review step does not: a reviewer can approve 10 unread drafts (images, captions, carousels) and then repeat 7 more times without ever seeing a preview.
**Fix:** confirm on every batch, show the item grid in the dialog, and require an explicit `approve` type-in above 25.

### S1-2 · Health panel reports a failing dependency as green
`backend/app/api/core.py:304-312, 409-423`

`_probe()` returns a bare HTTP code and is called on the **origin root** (`/v1` is not used): llama.cpp answers `GET /` with **415 Unsupported Media Type**. `healthy` is then computed as

```py
healthy = db_ok and all(v["http"] not in {"down", "unsafe-config"} for v in services.values())
```

so *any* code — 415, 404, 500 — counts as healthy. Result on screen: `llm 415` in a **green** pill next to `overall healthy`. Two defects in one:
1. the probe asks the wrong question (root instead of `/v1/models`, no auth), so it cannot distinguish "model server up" from "model server broken";
2. the aggregate ignores the code it just collected, so a 5xx LLM or a 500 from ComfyUI would still print "overall healthy".

I confirmed the LLM is genuinely fine (`POST /v1/chat/completions` → `OK`, 138 completion tokens), so today's verdict happens to be right for the wrong reason.
**Fix:** probe `/v1/models` for the LLM and `/system_stats` for ComfyUI, classify `ok / degraded / down`, make `healthy` require all `ok`, render the semantic status with the raw code as secondary text.

### S1-3 · Overview KPI row renders internal metric keys, one of them clipped
`frontend/src/App.jsx:641-660` (label is literally `{m.metric}`), values formatted by key substring at line 650.

Live labels captured: `content_total`, `content_published`, `consistency_samples`, `consistency_mean`, `consistency_min`, `approval_throughput`, `approval_pending`, `audit_rows`, `gate_rejections`, `restore_proofs`, and **`restore_proof_age_`** — the last one is the key `restore_proof_age_hours` cut off by the card, so the label is both raw *and* truncated. A user reading "approval_throughput 23" has no unit (items/hour? per day?) and no idea whether 23 is good. `gate_rejections 1` carries a note; the rest do not.
**Fix:** label map + unit + one-line definition per metric, and let labels wrap (no ellipsis).

### S2-1 · "12/12 certified" and "no hash" on the same product
Identity tab: all three personas `12/12 certified · insightface-buffalo_l · active`.
Persona detail: `Kit v1 · active · no hash`. DB: `identitykit.model_hash = ''` for all three kits.

Certification itself is real — `identity_refs.read_matrix_summary()` (`backend/app/services/identity_refs.py:61-90`) re-reads `assets/personas/<slug>/matrix/scores.json`, verifies every shot file still exists, and requires `embedder == "insightface-buffalo_l"`. But nothing ties that certificate to the kit's `model_hash`, and `face_embedding_ref` points at a PNG path (`assets/personas/ananya-iyer/reference/neutral.png`), not an embedding artifact. So: the matrix says the face is consistent *today*, the kit cannot say *which model* produced it, and the UI shows both claims side by side with no reconciliation. Swap the diffusion checkpoint tomorrow and every screen still says "certified".
**Fix:** surface both facts in one line ("matrix certified · kit model hash missing — certification not pinned to a model"), and refuse to mark a kit `active`-and-certified while `model_hash` is empty.

### S2-2 · Accounts tab offers actions that cannot apply
Accounts, `ST-14 Verification`: no credential at all (`IG user id —`, `Scopes —`, `Last verify: never verified`) yet **Verify credential / Enable live mode / Revoke credential** are all rendered and enabled.
`Zoya Khan`: badge `not connected` + `revoked`, but still shows `IG user id 1784…0000`, `Scopes instagram_content_publish`, `Token age 2 day(s)` — stale fields from the revoked credential presented as current.
All four personas show `Last verify: never verified`, i.e. **no credential in this install has ever been verified**, while `Enable live mode` sits one click away.
**Fix:** gate the three buttons on credential presence; for revoked credentials label the block "previous credential (revoked)"; make `Enable live mode` require a successful verify first.

### S2-3 · Scheduler is armed and will fire, presented as a footnote
Schedule tab: `jobs registered: 3 · armed: 3 · will fire: yes · mode: assisted`, three personas with `Runs automatically: yes`, next runs `2026-11-30T09:00:00+00:00`. Copy elsewhere (`.hermes.md`, POLICY) treats unattended work as something the owner opted into; the dashboard arms three per-persona draft jobs by default and shows the switch state in 11px muted text under a paragraph. Drafts-only is correctly stated, and this does not publish — but "armed by default" is the kind of default that should be opt-in and loud.
**Fix:** default to disarmed on a fresh install; if armed, render a persistent chip in the header (`scheduler armed · next 14:30`) rather than a footnote.

### S2-4 · 17 ungrouped nav items, no routing, reload loses place
`TABS` renders 17 siblings in one `<nav>` (Overview … Library), including `Persona detail` (a detail surface) and `Library` vs `Content` (two libraries). No `location.hash`, no `pushState`: I clicked Content → System → Schedule and `location.hash` stayed empty; `location.reload()` landed back on **Overview**. Consequences: no deep link to a persona or a queue filter, back button does nothing, and every refresh costs the user their place. Grouping is also a screen-reader problem (see S3-2).
**Fix:** hash routing (`#/content`, `#/personas/ananya-iyer`), persist last tab, group nav into Content / Review / Studio / System.

### S3-1 · Success chips fail WCAG AA by 0.04
Measured in the live page: `.tag.green` (and `.badge.ok`) render `#1a7f4b` on `#e6f5ec` = **4.46:1** at 11.5px — below the 4.5:1 AA floor for body text. 15 instances on Overview alone (`dry-run publishing`, every `done`, every `AI-GENERATED`). Red and blue chips pass.
**Fix:** darken `--ok` to `#15703f` (5.45:1 on `--ok-soft`, 6.14:1 on white). One-line change in `styles.css:11`.

### S3-2 · Nav is buttons, not tabs
`<nav aria-label="Studio sections">` containing `<button aria-current="page">`. `aria-current` is present and correct (good), but there is no `role="tablist"/"tab"/"tabpanel"`, no `aria-controls`, and the pending count is concatenated into the accessible name (`Approval queue (76)` is read out in full, and changes as the queue drains, so the name is not stable).
**Fix:** real tab semantics, count in a visually-separate `<span aria-hidden>` with `aria-describedby`.

### S3-3 · "file missing" on captions that legitimately have no file
Approval queue preview column prints `file missing` for the 2 pending caption items whose `payload_path` is `''` (verified in DB: 2 of 76 pending, kind=caption). A caption has no media; the label reads as corruption.
**Fix:** `caption — no media` for text kinds, reserve "file missing" for image/video payloads that are absent.

### S3-4 · Guidance floods duplicates, no triage
`Guidance (81)`: 5 consecutive near-identical warnings for one persona ("Draft image has been pending for 50.0h / 49.9h / 49.8h …"), interleaved with 3 persona-level actions. Nothing groups by persona or severity above the fold; the items that need a decision (killed persona, revoked credential, no credential) are buried in the same list as the noise.
**Fix:** dedupe by (persona, rule) with "×5 oldest 50.0h", pin `action` items above `warn`, add severity filter.

### S4-1 · Personas tab has one action
Persona cards expose only `Kill` (plus copy). Edit / Identity / Schedule all live behind other tabs, so the card that represents a persona cannot navigate to it.
### S4-2 · Number formatting is key-driven
`Number(m.value).toFixed(m.metric.includes("consistency") … ? 3 : 0)` — `approval_throughput` and `audit_rows` lose decimal meaning, `restore_proof_age_hours` would print as an integer hour count with an underscore label. Units belong in the metric definition, not in a string match.
### S4-3 · Inbox is honest but inert in dry-run
`No live token — fetch disabled in dry-run` + paste-an-inbound-comment. Correct, clearly labelled; just note that the tab is a form, not an inbox, and reads as empty on first visit.

---

## 3. Verified working (do not regress)

- Dry-run banner persists in the header on every tab; `dry_run=true` from `/api/health`.
- AI disclosure present on every persona's profile blurb and as `AI-GENERATED` on content rows.
- Global kill switch + per-persona kill both present; `global_kill_switch:false` matches DB.
- Numbers: `content_total 100` = 77 draft + 21 approved + 2 rejected; `approval_pending 76` = pending rows; `audit_rows 415` = auditlog count; approval tab badge 76 = same query.
- Audit chain self-check: `chain valid · 415 rows`; Activity and Audit log both read the same table.
- Approval rows carry `expires_at` and expired rows are non-decidable (`expired rows stay visible but cannot be decided`).
- Export bundle path is described as the supported manual publishing route, with C2PA + audit verdict; dry-run publish is labelled as "logs a payload locally".
- Inbox copy: read-only moderation intake, nothing auto-sent, replies are drafts.
- Voice: local-only, `assets/audio/` output, states it enters no queue.
- Blender: detected `Blender 5.3.0`, output goes to drafts with labels.

## 4. Not verified (stated, not assumed)

- Backend-down / API-500 UX: not exercised (would require killing the API on a live machine).
- Mobile/narrow viewport layout: not exercised; the 1440×1000 emulation is the only geometry audited after screenshots went black.
- Any real publish path: impossible in this install (`dry_run=true`, zero credentials ever verified).
- Restore on Windows: still blocked (`PermissionError [WinError 5]`), untouched by this audit.
- Per-tab visual polish (spacing/alignment inside Content, Library, Accounts) — DOM evidence only, not pixels.

## 5. Fix plan

Ordered by damage. Each item has an acceptance check the local-LLM monitor can evaluate mechanically.

| # | Change | Files | Acceptance |
|---|---|---|---|
| P0-1 | Confirm every batch decision; grid of items in dialog | `App.jsx` | No code path calls `batch()` without a shown confirm dialog |
| P0-2 | Probe `/v1/models` + `/system_stats`; `ok/degraded/down`; `healthy` requires all ok | `core.py` | `healthy` is false when any service is `degraded` or `down`; llm no longer reports 415 |
| P0-3 | Humanized KPI labels + units + wrap | `App.jsx` | No rendered label matches `^[a-z_]+$`; no truncated key |
| P1-1 | Identity: reconcile certified vs kit hash; block activation without hash | `App.jsx`, `identity_refs.py` | Identity row for a kit with empty hash is not shown as plain "certified" |
| P1-2 | Accounts: gate actions on credential; label revoked block as previous | `Management.jsx` | Buttons absent/disabled when `credential is None` |
| P1-3 | Hash routing + grouped nav + tab semantics | `App.jsx`, `styles.css` | Reload keeps tab; `location.hash` non-empty; `role=tablist` present |
| P2-1 | `--ok` → `#15703f` | `styles.css` | Contrast ≥ 4.5:1 measured live |
| P2-2 | Caption preview wording | `App.jsx` | No "file missing" for kind=caption |
| P2-3 | Guidance dedupe + severity ordering | `Management.jsx` | Same persona+rule appears once with a count |

## 6. Monitoring protocol (local LLM)

`scripts/dashboard_audit_monitor.py` collects evidence from the running app (HTTP probes, DB counts, static checks on the built source), writes it as a compact JSON evidence bundle, and asks the local `studio-llm` (`:18435/v1`, the same model the app uses) to adjudicate each acceptance criterion as `PASS` / `FAIL` / `UNKNOWN` **with the evidence ids it relied on**. It refuses to pass a criterion with no evidence, records the verdict + the model's reason in `docs/audit_monitor_log.md`, and exits non-zero on any `FAIL`.

Guardrails on the monitor itself: loopback-only URLs, no credential values in the bundle or the log, `dry_run` untouched, no cron job created, and the LLM is asked for strict JSON so a hallucinated pass is visible as an unparseable or evidence-free verdict.

---

## 7. Execution record (2026-11-30, same day)

Executed in the order of section 5. Every item below was verified against the running app, not just compiled.

| # | Status | What changed |
|---|---|---|
| **NEW P0-0** | ✅ done | **Every image preview in the approval queue was invisible.** Two independent causes: (a) `content_service` stored `str(Path.relative_to(...))` → `assets\\personas\\…` on Windows while `assetUrl` only stripped forward slashes; (b) `vite.config.js` proxied `/api` but not `/assets`, so the dev origin answered image URLs with `index.html`. Result: 74 of 76 pending rows rendered `file missing`. Fixed with `.as_posix()` in `content_service.py` + `provenance.py`, a backslash-normalising `assetUrl`, a `/assets` proxy, and a one-off `scripts/fix_asset_paths.py` backfill (**231 stored values repaired**, DB backed up first). Live check: **74/74 thumbnails load, 0 "file missing"**. |
| P0-1 | ✅ done | `handleBatchDecide` no longer calls the API for small batches; any selection opens the confirm sheet, which now renders the item grid (thumb, persona, kind, caption) and only `confirmBatchDecide` performs the write. |
| P0-2 | ✅ done | `_probe_detail()` classifies `ok / degraded / down`; LLM probed at `/v1/models`, ComfyUI at `/system_stats`; payload gains `all_ok` and `degraded[]`; the panel shows `ok 401`, `ok 200` and `all services ok` instead of a green `415`. |
| P0-3 | ✅ done | `METRIC_META` maps every key the API returns (including `safety_blocks.*`) to a label + unit + one-line meaning; labels wrap instead of clipping, so `restore_proof_age_` is gone (now `Restore proof age days`). |
| **NEW P0-4** | ✅ done | The System tab never loaded: nothing called `loadSystem()` on tab entry, so it sat on "Loading system status…" forever unless you pressed Refresh. Added a tab-entry effect. |
| P2-1 | ✅ done | Light-theme contrast pass. Shipped tokens (verified in `frontend/src/styles.css`): `--ok: #047857` (5.48:1 on white). The kind chips (`.tag.blue`) resolve to `--accent-ink` `#3730a3` on `--accent-soft` `#eef2ff` = **8.88:1**. (An earlier draft of this row cited `--ok → #15703f` and `.tag.blue → #2159c9`; neither hex is present in the shipped stylesheet — the token scheme above is what actually ships, and all values clear 4.5:1.) |
| P2-2 | ✅ done | Caption rows render `caption — no media`; "file missing" is reserved for payloads that should exist. |
| P1-3 | ◐ partial | Hash routing shipped (`#/approval-queue` restores the section on reload, back button works, the deep link selects the right tab). Nav grouping and `role=tablist` semantics were **not** shipped: switching to `role="tab"` broke 9 existing tests that query nav by `button` role, and the project's tests are the contract — reverting was cheaper than rewriting them today. |
| P1-1 | ✅ done | Resolved in `5c2b2dd` (P1-1/P2-3 follow-up commit). The matrix verdict is now honest about the missing checkpoint: when `identitykit.model_hash` is absent the combined status reads **"matrix certified · not pinned to a checkpoint"** instead of a bare "12/12 certified" (see `frontend/src/Management.jsx`, marker `not pinned` / `certified`). |
| P1-2 | ☐ backlog | Accounts still offers Verify / Enable live mode / Revoke on personas with no credential, and shows stale IG user id + token age for the revoked one. |
| P2-3 | ✅ done | Resolved in `5c2b2dd`. `backend/app/services/coach.py:_group_rules` collapses near-identical rows by `(scope, title)` into one row carrying `count`, appends `×N` to the title, keeps the oldest example in the detail, and preserves the first action target; the frontend surfaces the count (`Management.jsx` renders `Duplicates grouped: N items`). Sorting by severity (`action` › `warn` › `info`) is retained. |

**Verification run** (re-measured 2026-12-01)
- `backend/tests` — **425 passed** (3:03).
- `frontend` vitest — **53 passed**; `npm run build` clean (346.24 kB / 106.48 kB gzip).
- Live: health panel loads on entry, KPIs humanised, 74/74 previews render, contrast clean, batch dialog opens and cancels.
- Two test-level changes were required and are deliberate: KPI assertion now expects the humanised label and rejects the raw key; tests reset `location.hash` between cases because routing now persists state.

> **Reconciliation note (2026-12-01).** The rows above were re-checked against the shipped code rather than the audit-day prose. Three were stale and are now corrected: **P1-1** and **P2-3** were shipped in `5c2b2dd` but left marked backlog here; **P2-1** cited two hex values (`#15703f`, `#2159c9`) that are not present in `styles.css` — the actual token scheme is recorded above. P1-3 (partial) and P1-2 (backlog) remain accurate. Backend/frontend test counts are the current suites; the original audit-day snapshot was 263/11.

**Monitor** — `scripts/dashboard_audit_monitor.py` collects six evidence bundles (health payload, metric-key coverage, queue-vs-disk reconciliation, `/assets` content-type from both origins, source invariants for the batch gate + routing, measured colour ratios) and asks the local `studio-llm` to adjudicate. First run returned **C4 FAIL** — correctly: `safety_blocks.nsfw` was unmapped at the time. After the map fix and one evidence-parser correction (quoted keys), the run is **6/6 PASS, exit 0**. History is appended to `docs/AUDIT_MONITOR_LOG.md`; runs are kept as JSON under `data/audit_monitor/`.

Re-run any time with:

```bash
PYTHONPATH=. .venv/Scripts/python.exe scripts/dashboard_audit_monitor.py
```

Exit `0` all pass · `2` any FAIL · `3` any UNKNOWN or LLM unreachable (UNKNOWN never rolls up to a pass). The monitor is read-only: it approves nothing, publishes nothing, and creates no schedule.
