# APP INTEGRATION PLAN — one studio, everything wired

Project: `indian-instagram-virtual-girlfriend-profile`
Plan date: 2026-11-24 · Author: Hermes (audit of the live repo + running stack)
Normative precedence is unchanged: **GUARDRAILS.md > ARCHITECTURE.md > this plan > task bodies.**
Nothing here relaxes H1–H7. Where this plan proposes an outbound path (live publishing) it is
marked as an explicit owner decision, never a silent change.

---

## 0. What this plan is

A blueprint to turn the current working-but-fragmented prototype into **one integrated application**
("Studio One"): every capability the project owns — personas, identity kits, generation, approval,
scheduling, publishing, inbox, provenance, audit, guidance, model services, content library —
reachable from one shell, backed by one API layer, one data model, and one durable job system.

It is a plan, not a build. Each phase has exit criteria and a verification command.

### Phase status

| Phase | State | Evidence |
|---|---|---|
| 0 baseline + decisions | **done** 2026-11-24 | `docs/verification/baseline-2026-11-24/`, `docs/APP_DECISIONS.md` |
| 1 consolidation | **done** 2026-11-24 | `docs/verification/2026-11-24_phase1_consolidation.md`; 138 tests pass; one `/api` origin live |
| 2 durable data + migrations | next | — |
| 3–7 | pending | — |

---

## 1. Current state audit (verified against the live repo on 2026-11-24)

### 1.1 Running stack (real, checked)

| Service | URL | State |
|---|---|---|
| FastAPI backend | http://127.0.0.1:8000 | LISTENING, `/docs` → 200 |
| Vite dashboard | http://127.0.0.1:5173 | LISTENING → 200 |
| llama.cpp (`studio-llm`) | http://127.0.0.1:18435 | LISTENING |
| ComfyUI | http://127.0.0.1:8188 | LISTENING |
| Windows task `HermesStudio_KeepAlive` | every 5 min | idempotent relaunch |

DB: `data/studio.db` → persona 3 · identitykit 3 · contentitem 13 · approvalqueue 12 ·
accountcredential 2 · auditlog 31 · systemstate 0.
All three personas active, cadence `{"every_days": 3, "time": "09:00"}`; two credentials stored
(dry-run only); one persona has no credential.

### 1.2 Already integrated (keep, do not rebuild)

- Personas: list, detail, edit (bio/disclosure/locale/occupation/aesthetic/languages/personality/cadence), kill switch per persona.
- Generation: image / caption / story / reply-draft via worker queue; job polling in UI.
- Approval queue: filter by persona, select all/none, batch approve/reject, large-batch confirm dialog, expiry visibility, reference-vs-candidate compare modal.
- Publishing: per-item dry-run publish; credential store/verify/live-toggle/revoke; global + per-persona kill switches.
- Inbox: read-only groups + "draft a reply" (creates a draft, never sends).
- Audit: list + hash-chain verify badge.
- Metrics, activity feed, guidance, playbook, day/night/glass themes, static asset serving, launcher + health checks, 24 backend test files.

### 1.3 Fragmented / orphaned (the integration debt this plan clears)

| # | Gap | Evidence |
|---|---|---|
| G1 | **Dead duplicate modules** — `config_new.py` (imports non-existent `..api.database`), `schemas_new.py` split from `schemas.py`, `services/activity.py.bak`, `__pycache__/routes_new.pyc` with no source | file listing + diff |
| G2 | **Two router layers + proxy hack** — core routes in `main.py`, management routes in `api/routes.py`; frontend calls `/api/api/...` because `vite.config.js` strips the first `/api` | `frontend/src/api.js`, `vite.config.js` |
| G3 | **Content library not in the app** — `content/voices/*`, `content/prompts/*.jinja` (incl. `scene_ananya/meera/zoya`), `content/calendars/*`, `docs/scene_bible*.md`, `docs/interconnected_reels_bible.md`, `docs/visual_storyboard.html` exist as files but no UI reads or edits them; the generator uses only generic templates | repo tree, `content_service.py` |
| G4 | **Scheduler is invisible** — cadence lives in `Persona.cadence` JSON; no UI to edit it, no next-run view, no calendar, no "run now", no run history; scheduler silently generates drafts | `scheduler.py`, dashboard tabs |
| G5 | **No persona creation UI** — `POST /personas` exists, dashboard cannot add a persona | `main.py`, App.jsx |
| G6 | **Identity kits are file-only** — no UI to view canonical refs, compare kit versions, inspect locked descriptors/seed policy, or re-run the 12-shot consistency matrix from the app | `assets/personas/<slug>/`, scripts |
| G7 | **No caption/copy editing before approval** — ARCHITECTURE section 5 step 6 promises "approve / reject / **edit**"; only decide exists | `approval.py`, App.jsx |
| G8 | **Content tab is a flat table** — no gallery grid, no filters (kind/status/persona/date), no per-item provenance drawer (seed, full prompt, model hash, phash, c2pa) | App.jsx |
| G9 | **Audit explorer is shallow** — rows show hash only; `detail` payload is returned by the API but never rendered; no filters, no export, no verify-per-row | `main.py::_audit_out`, App.jsx |
| G10 | **No system/settings surface** — model endpoints, feature flags, scheduler status, service health, logs, backup/restore, kill switches are scattered or CLI-only | health payload, scripts |
| G11 | **Jobs are ephemeral** — worker job store is in-memory; restart loses history; no durable run record | `worker.py`, `main.py::job_status` note |
| G12 | **Video fallback implemented but unwired** — `video_fallback.py` (ffmpeg Ken-Burns) exists; `feature_video=False` and nothing calls it | `video_fallback.py`, config |
| G13 | **Live publishing unreachable by design** — RUNBOOK section 5: live Graph API needs a public URL/tunnel, which conflicts with H1 local-only; there is no supported path today | RUNBOOK, ARCHITECTURE section 5 step 8 |
| G14 | **No frontend tests / build gate** — `make test` is backend-only; `npm run build` is never verified; no lint | Makefile, package.json |
| G15 | **Scoring integrity gap** — `content_service.py:330` assigns `consistency_score = 1.0` when no canonical reference exists ("first-run anchor"), which passes the threshold gate with zero evidence and inflates metrics. Current DB: only 1/13 items carries a score; `/metrics` mean/min are computed over non-null scores with no sample count, so it reads `1.0` from that single row. MILESTONES' "6 rejected @ 0.0 / mean 0.708" caveat is stale vs the current DB | `content_service.py`, live `/metrics`, DB query |

---

## 2. Target application definition

**Product:** *AI Character Studio* (single desktop-class local web app).
**Shell:** one React SPA, left-nav modules, light theme default (owner preference), day/night/glass retained.

**Module map (every existing capability gets exactly one home):**

| Nav module | Owns | Key actions |
|---|---|---|
| Dashboard | cross-persona health + today's queue + guidance | quick generate, kill switches, jump links |
| Personas | Persona CRUD, bio/disclosure, cadence summary | create, edit, kill/revive, open detail |
| Identity | IdentityKit versions, canonical refs, brand kit, matrix | view/compare, regenerate anchors, run matrix, drift report |
| Studio | generation console for all kinds | generate (with calendar/scene-bible briefs), batch, job monitor |
| Queue | approval gate | review, edit copy, compare, batch decide, expiry |
| Schedule | cadence + calendar + runs | edit cadence, next-run preview, run now, history |
| Publish | accounts + publish pipeline | store/verify/revoke token, dry-run, live opt-in, history |
| Inbox | inbound moderation | read, draft reply, approve-as-content |
| Library | voices, prompt templates, scene bibles, calendars, storyboards | read/edit, insert-into-brief |
| Analytics | quality-only metrics | consistency distribution, approval throughput, rejection reasons |
| Audit | append-only log | filter, detail drawer, export, chain verify |
| System | services, jobs, backups, settings | health probes, logs, backup/restore, kill switches |

**Invariants carried over (non-negotiable):** loopback-only model clients; disclosure required before
approval; `decided_by="user"` always; publish impossible without an approved queue row; scheduler
produces drafts only; inbound read-only; audit append-only and hash-chained; no auto-DMs; metrics
free of engagement/addiction proxies.

**New invariant introduced by this plan:** *every feature must be reachable in the UI.* A capability
that exists only in a script or a raw API call is treated as unfinished (this directly answers the
owner requirement "every feature must be accessible").

---

## 3. Target architecture

```
┌───────────────────────────── ONE APP SHELL (React SPA, built, served by FastAPI) ─────────────────────────────┐
│  Dashboard · Personas · Identity · Studio · Queue · Schedule · Publish · Inbox · Library · Analytics · Audit · System │
└───────────────────────────────────────────────┬──────────────────────────────────────────────────────────────┘
                                                │  /api/*  (single versioned REST contract, OpenAPI at /docs)
┌───────────────────────────────────────────────▼──────────────────────────────────────────────────────────────┐
│ FastAPI  backend/app                                                                                           │
│   api/            one package: core.py, personas.py, identity.py, studio.py, queue.py,                         │
│                   schedule.py, publish.py, inbox.py, library.py, analytics.py, audit.py, system.py              │
│   services/       content_pipeline, identity, approval_gate, publisher, scheduler, inbound,                     │
│                   provenance, labeling, safety, credentials, audit, jobs                                         │
│   db/             engine, models, migrations, seed                                                               │
└───────┬───────────────────────────────┬───────────────────────────────┬───────────────────────┬──────────────┘
        │                               │                               │                       │
   SQLite (studio.db)            Local model services              assets/ + content/        Outbound (ONLY):
   + durable Job table           llama.cpp :18435                 (kits, refs, media,        Graph API client
   + RunLog table                ComfyUI :8188                    voices, prompts,           post-approval,
   + migrations                  InsightFace + NSFW onnx          calendars, bibles)         dry-run default
```

Changes vs today:
1. **One API package** (`backend/app/api/`) replaces `main.py` routes + `api/routes.py`.
2. **One HTTP origin in production**: FastAPI serves `frontend/dist`, so there is no dev-proxy
   rewrite and no `/api/api`. Vite proxy stays only for `npm run dev`.
3. **Durable jobs**: `Job` table (id, kind, payload, status, progress, error, created/finished) —
   survives restart, feeds Schedule → RunLog and Studio → job monitor.
4. **Single config module** (`config.py`); env prefix `STUDIO_`, `.env`, loopback validator kept.
5. **Migrations** for every schema change; existing DB upgraded in place, never dropped.

---

## 4. Data model changes (additive; nothing destructive)

| Entity | Change | Why |
|---|---|---|
| `Job` (new) | id, kind, actor, payload json, status(`queued|running|done|error|cancelled`), progress, error, result json, created_at, finished_at | durable worker history; UI job monitor; scheduler runs |
| `ScheduleRun` (new) | id, persona_id, job_id, trigger(`cron|manual`), started_at, finished_at, items_created, ok, error | schedule history + analytics |
| `ContentItem` | add `edited_from_id` (self-ref) + `edit_count`; keep status machine | "edit before approval" with provenance of the edit |
| `Persona` | cadence normalized fields kept as JSON but validated by schema (`every_days`, `time`, `enabled`) | cadence editor |
| `IdentityKit` | add `parent_version`, `rendered_at`, `matrix_report_path` | kit comparison + matrix results |
| `ApprovalQueue` | keep; add `superseded_by` when a newer draft supersedes | queue hygiene |
| `AuditLog` | unchanged (append-only, hash-chained) | guardrail |

Migrations are plain SQLModel/SQLite ALTER + backfill scripts, versioned under `backend/migrations/`,
applied at startup by `db/migrate.py` (idempotent, logged to AuditLog).

---

## 5. Module specifications

Each row is deliverable scope, not a vague aspiration. "Endpoint" = new/changed REST call.

### M-A Shell, navigation, theming
- Left-nav module registry; pending-queue badge; global kill banner; command-palette style quick action (Ctrl+K) to jump to any module.
- Theme toggle retained (day default).
- Endpoints: none new.

### M-B Personas
- Create/edit/deactivate personas in UI (slug validation, handle format, age band locked 23–30).
- Disclosure line enforced in bio at API **and** UI (existing rule, better errors).
- Cadence summary card + link to Schedule.
- Endpoints: `POST /api/personas` (exists), `PATCH /api/personas/{slug}` (exists), `GET /api/personas/{slug}` (merge detail endpoint in).

### M-C Identity
- Kit version timeline; canonical ref sheet viewer (front/3-4/profile/neutral) with candidate overlay.
- Locked descriptors, wardrobe, palette, negative prompts, seed policy, camera defaults, model hash.
- "Render anchors" + "Run 12-shot matrix" buttons → job; results written to kit + `matrix/scores.json`; pass/fail vs `CONSISTENCY_RUBRIC.md` threshold.
- Drift report: mean/min consistency over recent items; warn when below threshold trend.
- Endpoints: `GET /api/personas/{slug}/kit`, `POST /api/personas/{slug}/kit/render`, `POST /api/personas/{slug}/kit/matrix`, `GET /api/personas/{slug}/drift`.

### M-D Studio (generation console)
- Kind selector: image / caption / story / reply-draft / **video (Ken-Burns fallback)**.
- Brief input augmented by **Library**: pick a calendar slot or scene-bible card → prefills prompt + negative prompts.
- Batch size control; advanced: seed override, retries.
- Job monitor (durable): progress, cancel, rerun; failure reasons surfaced.
- Endpoints: `POST /api/studio/generate` (wraps worker), `GET /api/jobs`, `POST /api/jobs/{id}/cancel`.

### M-E Queue (approval gate v2)
- Review drawer: media, caption editor (edit creates `edited_from` lineage), disclosure + label checkmarks, consistency score vs threshold, provenance line.
- **Review is an Instagram replica** (amendment 3 in `DECISION_C1_C4.md`): the drawer opens on a
  feed-accurate card — 40px avatar, handle, 1:1 media, action row, caption — so the operator
  approves the post, not a form. Same card renders the publish packet, and a compact variant
  renders each live post on the Feedback page. Implementation: `frontend/src/InstagramPreview.jsx`
  (+ `.ig-*` rules in `styles.css`), payload from `backend/app/services/post_preview.py`.
  - Caption in the card comes from the **same resolution the hand-off uses** (disclosure applied),
    so review text and published text cannot drift.
  - A draft card says "not posted yet" — no invented engagement, no zero-likes placeholder.
  - Heart/comment/share/bookmark are **decorative** (`aria-hidden`, no handlers). A preview must
    not behave like a live post.
  - Endpoints: `GET /api/content/{id}/preview`, `GET /api/feedback/{persona}/posts?limit=30`.
- **Feedback page** (`frontend/src/FeedbackCapture.jsx`, nav: Workspace → Feedback): lists posted
  items per persona with the live card, takes one operator-typed reading per post (likes, saves,
  comments, reach, note → `POST /api/feedback`), and shows verbatim the learnings block that the
  next brief will receive. Readings are advisory text only: they cannot publish, schedule, or
  approve anything, and the learnings block names no raw metric values.
- Filters: persona, kind, min score, disclosure missing, expired.
- Batch approve/reject with confirm (existing behavior, kept) + select-filter shortcut ("all below 0.62").
- Endpoints: `PATCH /api/content/{id}` (caption edit, audited), existing decide/batch.

### M-F Schedule
- Cadence editor per persona (enabled, every_days, time) replacing raw JSON editing.
- Next-run preview from APScheduler; "Run now" (drafts only); run history table (ScheduleRun).
- Drafts land in Queue with actor `system:scheduler`.
- Endpoints: `GET/PATCH /api/personas/{slug}/cadence`, `GET /api/schedule`, `POST /api/schedule/run`, `GET /api/schedule/runs`.

### M-G Publish
- Account cards: ig_user_id (masked), mode dry-run/LIVE, scopes, verify, revoke, token age.
- Per-item dry-run publish (existing) + **publish history** with Graph payload echo.
- Live opt-in: explicit two-step (toggle + type-to-confirm), audited, plus a hard note that live
  requires the public-URL decision in section 8 D1.
- Rate-limit/backoff status visible; 429s leave item `approved`.
- Endpoints: existing credential routes consolidated under `/api/accounts/...`; `GET /api/publish/history`.

### M-H Inbox
- Read-only grouped comments/DMs; "Draft a reply" (existing) creates a Queue draft tagged with inbound source id.
- Untrusted-data notice permanently visible; reply drafts show the sanitized source text.
- No send button anywhere (H7) — enforced by absence of endpoint.

### M-Library
- File-backed editor for `content/voices/*`, `content/prompts/*.jinja`, `content/calendars/*`,
  `docs/scene_bible*.md`, reels bible, storyboards. Read default; edit writes through a safe
  writer (path allowlist, no traversal) and audits.
- "Use in Studio" deep-link prefilling the brief.
- Endpoints: `GET /api/library?type=...`, `GET/PUT /api/library/{type}/{name}`.

### M-J Analytics
- Consistency histogram/distribution per persona; rejection reasons; approval throughput; queue age.
- Excludes follower growth/retention/intimacy proxies (H6) — keep the existing metric whitelist.

### M-K Audit
- Explorer: filter actor/action/subject/date; detail drawer shows full payload JSON; CSV export; "Verify chain" button (existing) per query.
- Endpoints: extend `GET /api/audit` with filters + `detail`; `GET /api/audit/export`.

### M-L System
- Service health probes: llama.cpp `/health`-ish, ComfyUI object count, backend DB, disk, ffmpeg, GPU free VRAM (from `check_env.sh` data).
- Kill switches (global + per persona) with persist-across-restart (existing behavior, surfaced).
- Jobs table browser; scheduler status; log tail viewer; backup now / restore; settings read-only view (endpoints, thresholds, feature flags) with edit limited to `.env` + reload.
- Endpoints: `GET /api/system/health`, `GET /api/system/logs`, `POST /api/system/backup`, `POST /api/system/restore`, `GET /api/system/settings`.

---

## 6. Backend consolidation (concrete cleanup list)

1. Delete `backend/app/config_new.py`, `backend/app/services/activity.py.bak`, stray `__pycache__/routes_new.pyc`. (`test_publisher_live_new.py` was checked against `test_publisher_live.py`: no test-function overlap, so it is retained.)
2. Merge `schemas_new.py` into `schemas.py`; rename `schemas.py` content to one module.
3. Move every route into `backend/app/api/*.py`; `main.py` keeps app factory, lifespan, mounts, seed.
4. Fix the dev proxy: keep Vite proxy for dev; production build served by FastAPI at `/` with SPA fallback. Remove the `/api/api` base from `frontend/src/api.js`.
5. Single `jobs` implementation: replace in-memory dict with `Job` table + worker that updates rows.
6. Add `db/migrate.py` + `backend/migrations/0001_init.py` (current schema) … forward.
7. Consolidate duplicate credential routes (`main.py` vs `api/routes.py`) into `/api/accounts`.
8. Wire `video_fallback.ken_burns` behind `feature_video` and expose it in Studio as kind `video`.
9. Frontend: component-per-module folders, shared UI primitives, error boundary, loading/empty states, keyboard nav, aria labels, no inline theme colors outside `styles.css` tokens.

Target: `pytest` green (existing 24 files) + new tests for every new endpoint + frontend `vitest` smoke tests + `npm run build` in CI.

---

## 7. Phased roadmap

Each phase ends with a verification command and a GUARDRAILS section 5 sign-off.

### Phase 0 — Baseline freeze (½ day)
- Pin current commit; snapshot DB (`scripts/backup_studio.py`); record `make status` + `pytest -q` output.
- Decide section 8 open questions D1–D5.
- Exit: baseline artifacts committed under `docs/verification/baseline-2026-11-24/`.

### Phase 1 — Consolidation (2–3 days)
- Do section 6 items 1–8. No behavior change.
- Exit: `pytest -q` green; `grep -rn "api/api\|config_new\|_new.py" backend frontend/src` empty; `make start` still brings the stack up.

### Phase 2 — Durable data + migrations (2 days)
- `Job`, `ScheduleRun`, `ContentItem` edit lineage; migrate.py; backup/restore endpoint + UI stub.
- Exit: restart backend → job history survives; migration replay is a no-op; test `test_migrations_idempotent`.

### Phase 3 — Core studio UX (4–5 days)
- M-B create persona, M-E review drawer + caption edit, M-D job monitor + video kind, M-C kit viewer.
- Exit: full loop driven in the browser — create persona → generate → edit caption → approve → dry-run publish — with audit rows at each step; guardrail tests still green.

### Phase 4 — Schedule + Publish surfaces (3 days)
- M-F cadence editor/calendar/run history; M-G account cards + publish history; scheduler triggers durable jobs.
- Exit: change cadence in UI → next-run preview updates; "Run now" creates drafts only (`test_scheduler_creates_drafts_only`); dry-run history visible per item.

### Phase 5 — Library integration (2–3 days)
- M-Library reader/editor wired to Studio briefs; scene bibles + calendars become first-class.
- Exit: pick a calendar slot in Studio → brief prefilled from `content/calendars/<slug>.md`; edit a voice file via UI → audited, reflected in next generation.

### Phase 6 — Observability + hardening (3 days)
- M-K audit explorer, M-L system health/logs/backup, M-J analytics; frontend tests + build gate; accessibility pass.
- Exit: `npm run build` clean; vitest smoke green; audit chain verify from UI; backup→restore round-trip on a scratch copy.

### Phase 7 — Sign-off (1 day)
- Full GUARDRAILS section 5 checklist with evidence per phase; RUNBOOK updated for the new UI; README quick start refreshed.
- Exit: `docs/RUNBOOK.md` section 11 "App modules and how to operate them"; owner walkthrough recorded.

Total ≈ **17–20 working days** of agent sessions, parallelizable across phases 3–6 once Phase 2 lands.

---

## 8. Open decisions (owner input required — do not assume)

| ID | Decision | Options | Recommendation |
|---|---|---|---|
| D1 | **Live publishing reachability.** RUNBOOK section 5 says live needs a public URL/tunnel, which conflicts with H1. | (a) Ship dry-run + manual export of Graph payloads; user posts by hand. (b) Explicitly permit a tunnel for the Graph API client only, with owner consent recorded in GUARDRAILS. (c) Build a local "copy payload → open IG composer" helper. | (a)+(c): keeps H1 intact, still usable. (b) only if the owner accepts amending GUARDRAILS section 4. |
| D2 | **Video scope.** Ken-Burns fallback exists. | (a) Ship as kind `video` in Studio. (b) Leave off. | (a) — zero VRAM cost, already implemented. |
| D3 | **Auth / multi-user.** Local single-user today. | (a) Keep localhost-trust. (b) Add a simple local PIN. | (a) — matches H1/local premise; document the trust boundary. |
| D4 | **Packaging.** Vite dev server + uvicorn today. | (a) Keep `make start` (dev server + API). (b) Production build served by FastAPI, one port. | (b) for the "proper app" feel; keep (a) for development. |
| D5 | **Scoring integrity.** `consistency_score=1.0` on no-reference renders + metric with no sample count. | (a) Require a rendered anchor before image generation; refuse otherwise. (b) Score as "unverified" and exclude from gate pass/fail; block approval until scored. (c) Keep 1.0 but annotate. | (a)+(b): fail-closed, consistent with H5/S4 evidence duty; also add `n=` to every metric. |

---

## 9. Risks

| Risk | Mitigation |
|---|---|
| Consolidation breaks a working guardrail path | Phase 1 is behavior-free; guardrail tests are the gate; baseline snapshot + rollback commit. |
| Scope creep into dark-pattern/engagement features | GUARDRAILS section 2 rejected list is a hard filter in every phase review. |
| Live-publishing pressure tempts a tunnel/auto path | D1 is an owner decision; until then the code has no live egress path (test-enforced). |
| Frontend becomes a second source of truth | All state mutations go through `/api`; the SPA never writes files or DB directly (Library writer is an API). |
| Local model services flake (VRAM, llama.cpp) | System health module surfaces it; Studio shows actionable status instead of silent failures. |

---

## 10. Definition of done (for the whole plan)

1. All 12 nav modules implemented and reachable; no capability exists only in a script.
2. One API package, one HTTP origin in production, OpenAPI docs accurate.
3. Durable jobs + migrations; backup/restore round-trip proven.
4. Full loop verified in a real browser end-to-end for all three personas, with audit rows at every transition.
5. Guardrail suite green, including: egress-blocked generation, publish-blocked-without-approval,
   no-approval-without-disclosure, no auto-DM path, audit chain integrity.
6. `npm run build` + frontend tests in the gate; `make start`/`make stop`/`make status` work from a clean clone.
7. RUNBOOK + README updated to describe the integrated app, not the prototype.
8. GUARDRAILS section 5 sign-off with evidence attached to each phase.

---

## Appendix A — Suggested kanban decomposition

| Card | Phase | Depends on |
|---|---|---|
| `ST-10` baseline freeze + open-decision register | 0 | — |
| `ST-11` delete dead modules, merge schemas | 1 | ST-10 |
| `ST-12` single api package + production static serving | 1 | ST-11 |
| `ST-13` durable Job/ScheduleRun + migrations | 2 | ST-12 |
| `ST-14` persona create UI + merged persona endpoints | 3 | ST-13 |
| `ST-15` queue review drawer + caption edit lineage | 3 | ST-13 |
| `ST-16` studio job monitor + video kind | 3 | ST-13 |
| `ST-17` identity kit viewer + matrix runner | 3 | ST-13 |
| `ST-18` schedule cadence UI + run history | 4 | ST-13 |
| `ST-19` accounts/publish history UI | 4 | ST-18 |
| `ST-20` library reader/editor + brief prefill | 5 | ST-13 |
| `ST-21` audit explorer + export | 6 | ST-13 |
| `ST-22` system health/logs/backup UI | 6 | ST-13 |
| `ST-23` frontend tests + build gate + a11y | 6 | ST-14…ST-22 |
| `ST-24` RUNBOOK/README refresh + owner walkthrough | 7 | all |

Appendix B — Verification commands (exit gates)

```bash
make status && curl -s localhost:8000/health
./.venv/Scripts/python.exe -m pytest -q backend/tests
cd frontend && npm run build && npx vitest run
./.venv/Scripts/python.exe scripts/egress_block_test.py
./.venv/Scripts/python.exe scripts/dry_run_all.py
curl -s localhost:8000/api/audit/verify
```
