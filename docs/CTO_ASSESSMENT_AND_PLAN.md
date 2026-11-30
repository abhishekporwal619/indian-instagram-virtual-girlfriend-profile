# CTO assessment and plan — "virtual girlfriend" product

Author: CTO review · Date: 2026-11-29 · Repo: `C:\HERMES\indian-instagram-virtual-girlfriend-profile`
Basis: live stack probe + code/doc read on 2026-11-29. Every claim below is tied to a file,
endpoint response, DB query or command; nothing is inferred from the README's claims alone.
Precedence unchanged: `docs/GUARDRAILS.md` > `docs/ARCHITECTURE.md` > this document.

---

## 1. Executive summary

1. **What exists is a content studio, not a virtual-girlfriend app.** There is no chat, no
   conversation memory, no voice I/O, no user-facing messaging of any kind. The product is a
   local pipeline that generates photoreal persona media, gates it through an approval queue,
   and dry-run-publishes to Instagram. The name promises companionship; the code delivers
   content operations.
2. **The engineering is real and above prototype grade** — 196 backend tests passing (live run,
   2026-11-29, 163 s), 5 frontend tests, hash-chained audit log (114 rows, chain valid), durable
   jobs, per-persona isolation, loopback-only model clients, egress-block proof. That foundation is reusable and valuable.
3. **Three claims in the docs are currently false in the running system**: scheduled drafts never
   fire (`next_run: null` on every job, 0 `schedulerun` rows), identity consistency is not
   measured (0 of 28 items carry a real score; 4 carry a hardcoded `1.0`), and live publishing is
   unreachable by design (Graph API fetches `image_url` server-side; the stack is loopback-only).
4. **One change is a product-level blocker.** `services/photo_realism.py` mandates that output
   "read as a real young woman" and bans "blender render"/"CGI" in negatives, while
   `GUARDRAILS.md section 4a` gives a toggle that disables the AI label, the safety filter and the
   approval queue. Individually defensible; together they produce undisclosed synthetic humans
   on a platform that now requires synthetic-media disclosure. That is not a settings question —
   it is the licence to operate.
5. **The strategic choice is product direction, not engineering.** Option A: keep the studio and
   make it honest and live. Option B: build the companion app the name implies, reusing persona
   IP, voice files and guardrails. Option C: studio as the content layer under a companion app.
   Recommendation: **C, sequenced — fix the studio in ~3 weeks, then build the companion MVP on
   top of the same backend.** A companion needs almost none of the Instagram machinery, and the
   studio gives the companion a face and a content engine.
6. **Nothing should be scheduled or published by an agent yet.** No commit boundary exists for the
   ~500 uncommitted lines plus 5 untracked modules (Blender, guardrail override, desktop
   launcher), and the fake consistency scores mean "approved" currently carries no evidence.

---

## 2. What the system actually is (verified 2026-11-29)

### 2.1 Running stack

| Component | Endpoint | State |
|---|---|---|
| FastAPI backend | `127.0.0.1:8000` | up, `/api/health` 200, `dry_run: true` |
| React dashboard | `127.0.0.1:5173` | up, 200 |
| llama.cpp `studio-llm` | `127.0.0.1:18435` | up (HTTP 415 on `/` is expected for the OpenAI-compatible route) |
| ComfyUI | `127.0.0.1:8188` | up, 200 |
| Blender 5.3.0 | Steam install, CLI | detected; 1 scene (`studio_card`) |

GPU: RTX 4070 SUPER, 12 GB, 10.2 GB free at probe.

### 2.2 Data (live SQLite `data/studio.db`)

| Table | Rows | Note |
|---|---|---|
| `persona` | 4 | 3 active (ananya-iyer, meera-sharma, zoya-khan) + `st14-verification` killed |
| `contentitem` | 28 | 12 caption/approved, 8 image/approved, 6 draft, 2 rejected |
| `approvalqueue` | 27 | 5 pending |
| `auditlog` | 114 | chain verified `ok` |
| `identitykit` | 3 | **all have `canonical_refs: {}`** |
| `accountcredential` | 3 | dry-run only |
| `job` | 14 | durable job history present |
| `schedulerun` | **0** | cadence has never produced a scheduled run |
| `systemstate` | 2 | `automation_mode=assisted`, `guardrails_enabled=true` |

### 2.3 Code surface

- Backend: `backend/app/api/` (core, management, library, audit, blender) + 20 services.
- Frontend: single `App.jsx` (~1,100 lines) plus `Management.jsx`, `ReviewDrawer.jsx`,
  `JobMonitor.jsx`. Tabs: Overview, Personas, Approval queue, Content, Inbox, Audit log,
  Schedule, System, Blender (uncommitted) + management surfaces (Accounts, Activity, Guidance,
  Playbook, Library, Persona detail).
- Content assets: 3 voice files, 8 Jinja prompt templates, 3 scene bibles, 18 scene cards,
  reels storyboard, 3 identity kits, brand kits with crop-surviving AI label.

### 2.4 Strengths worth protecting

- Approval state machine with a test that publishing without approval fails (4xx, not 500).
- Append-only hash-chained audit with `verify` endpoint and tamper test.
- Localhost-only model clients enforced in `config.py`, with an egress-block script that passes.
- Per-persona credential isolation, encrypted at rest, revocable, audited.
- Durable job table + schedule UI (ST-13/ST-18) — the plumbing a companion app needs anyway.
- Frontend build gate that runs tests before build.
- Real documentation habit: `RUNBOOK`, `APP_DECISIONS`, gap registers that admit what is blocked.

---

## 3. What is missing for a "virtual girlfriend app"

| Capability | State | Evidence |
|---|---|---|
| Conversational turn API (user ⇄ persona) | **absent** | no route matches chat/message/conversation; `grep` over `backend/app` finds only LLM client internals |
| Conversation persistence & memory | **absent** | no message/session/memory table among the 10 tables |
| Voice in/out (TTS/STT) | **absent** | no audio route, no TTS service in `services/` |
| Proactive messaging with consent | **absent** | `scheduler.py` only drafts content items |
| Character consistency across chat+media | **partial** | voice `.md` files exist and are strong; no runtime use outside caption generation |
| Safety layer for 1:1 emotional interaction | **absent** | `safety.py` is image NSFW + text gate for captions; nothing covers self-harm, coercion, minors, or attachment |
| Age verification / adult gating | **absent** | age band is a persona attribute, not a user gate |
| Account/auth for a real user base | **absent by decision (D3)** | localhost-trust; documented boundary |
| Distribution (installer, updates) | **partial** | `desktop/launcher.py` + `.cmd` wrappers, uncommitted, dev-only |
| Monetization surfaces | **absent** | and deliberately constrained by H6 |

**Conclusion:** the companion product is roughly 0% built. What we have is ~70% of a credible
*content studio* and ~30% of the reusable backend a companion would need (jobs, personas,
audit, guardrails, local model routing).

---

## 4. Risk register (CTO view)

Severity = impact × likelihood on the goal "ship an openly-labelled AI companion without platform
action, legal exposure, or user harm".

| # | Risk | Sev | Evidence | Action |
|---|---|---|---|---|
| **R1** | **Undisclosed synthetic humans.** `photo_realism.py` demands "genuine candid photo of a real young woman" and negatively prompts away "3d render"/"cgi"; `GUARDRAILS section 4a` lets one toggle disable AI label + safety filter + approval queue + kill switch. The combination can publish photoreal people with no disclosure. | **Critical** | `services/photo_realism.py:20-60`, `services/guardrails.py:OVERRIDABLE`, `POST /api/guardrails` | Split the toggle: `ai_label`, `safety_filter`, `kill_switch` become **non-overridable**. Keep realism as "photorealistic, not stylised" and keep the visible label + C2PA on every asset. Do this before any live token exists. **Done 2026-11-29:** override narrowed to `{content_gate, approval_queue}`; the three controls are unconditionally on and published as `guardrails.always_on`; an overridden gate now records `gate_passed: null` instead of a fake pass. |
| **R2** | **Approval gate has no evidence behind it.** 0 of 28 items have a real consistency score; 4 carry a hardcoded `1.0`, so `/api/metrics` reports `consistency_mean = 1.0` from fabricated values with no `n=`. | **High** | DB query; `/api/metrics`; `content_service.py` fake-anchor path; decision D5 still unimplemented | Implement D5 fail-closed: no anchor → no image draft. Delete/annotate the 4 `1.0` rows with an audit note. Add `n` to every metric. **Partly done 2026-11-29:** `/api/metrics` no longer invents `0.0` — unmeasured values are `null` and `consistency_samples` carries the count. **D5 is now implemented** in `content_service.py`: with no canonical reference the render is unscored (`consistency_score = null`, `detail.consistency = "unscored_no_reference"`, status `draft`, queued for a human) instead of being blessed with `1.0`. The 4 historical `1.0` rows were annotated to `null` with `metrics_correction` audit rows by `scripts/annotate_fake_anchor_scores.py` (live DB: `/api/metrics` now reports `consistency_samples: 0`, `consistency_mean: null`; audit chain verifies `ok, 118 rows`). |
| **R3** | **Cadence automation is dead.** Every scheduler job reports `next_run: null`; `schedulerun` is empty. `/api/schedules` computes a plausible `next_run` (2026-11-30) while `/api/health` reports null — two sources of truth, one of them wrong. | **High** | `/api/health`, `/api/schedules`, `scheduler.py::sync_jobs` | Fix `next_run_time` wiring; assert in a test that `next_run` is non-null after start; make `/api/schedules` read the same source. **Partly done 2026-11-29:** `/api/schedules` now reads APScheduler directly (`scheduler.job_state()`) and reports the truth — `next_run: null`, `blocked_by: ["job_registered_paused"]`, `will_run_automatically: false`, with the local computation demoted to `projected_slot`. Remaining: jobs are still registered with `next_run_time=None` (`scheduler.py:66`), so no cadence has ever fired. Arming them means unattended draft generation → owner decision, see section 9. |
| **R4** | **Identity consistency is unmeasurable.** All 3 kits have `canonical_refs: {}`; matrix run returns 400. "Consistent face" — the core promise — has no working verification. | **High** | `/api/identity-kits`; ST-24 gap G5 | **Fixed 2026-11-29.** The four sheets and 12-shot matrices already existed on disk; the live DB never imported them. `scripts/sync_canonical_refs.py` + `app/services/identity_refs.py` normalise Windows paths, verify every file, refuse silent overwrite, and audit each change. Live API now reports 4 refs per persona and 12/12 `matrix_pass: true` from `insightface-buffalo_l` for all 36 shots, with `embedder`/`scored_at` provenance. UI shows ref count and certified/uncertified matrix; a perceptual-hash fallback is explicitly refused as certification. |
| **R5** | **Live publishing is structurally unreachable.** Graph API fetches `image_url` server-side; no public host, and building a tunnel contradicts H1. D1's option A therefore cannot work as written. | **High** | `ARCHITECTURE section 5.8`, `APP_DECISIONS D1`, `publisher.py` | Choose honestly: **C (manual export bundle)** is the only path that works today and is compliant. Re-label "live publish" as not-supported until a public host decision is made in writing. |
| **R6** | **Restore is broken on Windows** (`WinError 5` on `os.replace`). Backup without restore is not a backup. | **Medium** | ST-24 section 3.10 | **Fixed 2026-11-29.** Restore now checkpoints, switches to DELETE journal mode, disposes the pooled engine, removes stale `-wal`/`-shm`, retries Windows sharing violations with backoff, then verifies `PRAGMA integrity_check` and the audit hash chain before reporting success. `test_system_api.py` simulates WinError 5 on the first replace and proves byte-exact restore + valid chain. Caveat: `data/.token_key` is still excluded from backups and must be copied separately. |
| **R7** | **No auth on a localhost app that an agent can drive.** D3 accepts this; but the same port can approve and publish. | **Medium** | `APP_DECISIONS D3`, no auth middleware | Add a local PIN/session before the app is used by anyone but the owner. Cheap, additive, unblocks safe agent assist. |
| **R8** | **No commit boundary.** 16 modified files (~500 lines) + 5 untracked modules live only in the working tree, including the guardrail override. No rollback point, no review trail. | **Medium** | `git status --porcelain` | **Fixed 2026-11-29.** Two reviewable commits: `b6e1a5b` "Phase 0: make the studio tell the truth about itself" and `6961343` (worker/scheduler honesty). `git status --porcelain` empty. |
| **R9** | **Documentation drift.** MILESTONES still describes 6 rejected `@0.0` rows that no longer exist; README claims a "verified" stack that includes the dead scheduler. | **Low** | MILESTONES section Known data caveat; live probe | One docs-reconciliation pass, dated, with the probe output attached. |
| **R10** | **Blender promotes renders that the image prompts forbid.** `photo_realism_negative` includes "blender render"; the Blender tab nevertheless injects renders into the same queue, so the two features contradict each other's quality bar. | **Resolved** | `photo_realism.py:44-50`, `/api/blender/status` | Decision: Blender is scene-composition staging only. Renders carry `staging_only: true`, get a UI badge, and are blocked from approve/publish/export (section 15.4). |
| **R11** | **Worker thread outlives its DB.** The test run was green (196 passed) but ended with an unhandled thread exception: `sqlite3.OperationalError: no such table: job` while a job-polling thread queried a dropped test DB. | **Low–Medium** | `pytest` run 2026-11-29, `PytestUnhandledThreadExceptionWarning` | **Fixed 2026-11-29.** Root cause was worse than teardown noise: the error was raised in the "mark running" write, outside the job's `except`, so it escaped `_loop` and killed the only consumer thread — every later job would sit `queued` while `/api/jobs` still answered 200. Status writes now go through `_update_quietly()` (logged, never fatal), `is_alive()`/`status()` are exposed on `/api/health` and `/api/system/health`, and `test_worker_resilience.py` pins all four paths. 205 passed, no thread warning. |

---

## 5. Strategic options

| Option | Scope | Effort | Risk | Verdict |
|---|---|---|---|---|
| **A — Studio only** | Fix R1–R9, ship honest Instagram content ops with manual export. | ~3 weeks | Low technical, medium platform (IG synthetic-media policy) | Necessary regardless; not sufficient as a product |
| **B — Companion app first** | Build chat/voice/memory companion, ignore the studio. | ~8–10 weeks | Medium; throws away the strongest asset (persona IP + labelled media pipeline + audit) | Rejected |
| **C — Studio as content layer, companion as product** | A now, then companion MVP on the same backend; catalogue content becomes the persona's "life" the companion references. | 3 + 8 weeks | Low→medium, staged | **Recommended** |

Why C: a companion's hard problems are (i) consistent identity, (ii) a believable, non-repetitive
character, (iii) safety in 1:1 emotional context, (iv) trust/provenance. The repo already solves
(i) partially, (ii) via voice bibles and scene bibles, (iv) via audit/disclosure. (iii) is the only
genuinely new build — and it is the one that determines whether the product is defensible.

---

## 6. Product definition (recommended): disclosed companion, not a deception product

**One-line:** a local-first, single-user app where the user talks with an openly AI, adult,
fictional character who has a consistent face, a written life, and a memory of the conversation —
with no engagement-maximizing mechanics and no undisclosed claims of humanity.

Non-negotiables carried from GUARDRAILS (unchanged):
- H1 local inference; H3 disclosure on every surface; H5 adults, non-explicit, no real-person
  likeness; H6 no dark patterns; H7 no outbound platform automation.
- New H4 interpretation for chat: the *human* is the author of anything that leaves the machine.
  In-app conversation is not "publishing" — that distinction must be written into GUARDRAILS section 0
  and the companion's own policy file before code lands.

Additions the companion needs (new document: `docs/COMPANION_POLICY.md`):
- **Age gate**: explicit 18+ confirmation, stored, with a clear "this is fiction" screen.
- **Crisis protocol**: self-harm/abuse signals → scripted de-escalation + real-world resources,
  never role-played. Escalation is logged (without message content) for safety review.
- **Attachment hygiene**: no streak pressure, no "don't leave me", no guilt, no simulated jealousy,
  no nudity/sexual escalation, no claims of sentience. Enforced by a reply-side content gate with
  the same audit trail as image safety.
- **Memory transparency**: the user can view and delete every stored memory in one screen.
- **Disclosure at turn level**: a persistent in-UI label plus the persona's own honest framing
  when asked "are you real?" (already written in `content/REPLY_POLICY.md`).

---

## 7. Roadmap

### Phase 0 — Freeze and make honest (week 1)

Goal: the repo and the running stack say only true things.

1. Commit the working tree on `cto/freeze-2026-11-29`, with the guardrail override reviewed
   and, if kept, rewritten to make `ai_label`, `safety_filter`, `kill_switch` non-overridable.
2. Implement D5 fail-closed scoring; annotate or delete the 4 fabricated `1.0` rows; add `n=` to
   `/api/metrics`.
3. Fix scheduler `next_run` and unify the two schedule sources.
4. Reconcile README/MILESTONES/APP_INTEGRATION_PLAN with the probe (dated section, not a rewrite).
5. Add a single `scripts/verify_all.sh` that runs: env check, pytest, frontend test+build,
   egress proof, health probe — one command, one report.

**Exit criteria:** `scripts/verify_all.sh` green; `/api/schedules` never reports a next_run the scheduler has not committed to
(`next_run` non-null **only** when APScheduler has one); `/api/metrics` carries `n`; guardrail matrix in `GUARDRAILS section 4a`
shows label/safety/kill as non-overridable; `git status` clean.

**Phase 0 execution log (2026-11-29, branch `phase0/freeze-and-honest`)**

| Item | State | Evidence |
|---|---|---|
| 1. Guardrail override reviewed and narrowed | **done** | `guardrails.OVERRIDABLE = {content_gate, approval_queue}`; `require_safety()`/`require_label()` unconditional; `state()["always_on"]` in `/api/health`; 8 new tests in `test_guardrails.py`; live probe confirms `overridable: [content_gate, approval_queue]` |
| 2. D5 fail-closed scoring, metrics `n` | **done** | `content_service.py`: no reference → `consistency_score = null`, `detail.consistency = "unscored_no_reference"`, status `draft`, audit `verdict: unscored_no_reference`; 4 historical `1.0` rows annotated by `scripts/annotate_fake_anchor_scores.py` (backup `data/studio.db.pre-anchor-fix.bak`); `/api/metrics` → `consistency_samples: 0`, `consistency_mean: null`; UI renders `—` + "not measured"; audit chain `ok (118 rows)` |
| 3. Scheduler `next_run` honesty | **reporting done, arming open** | `scheduler.job_state()`; `/api/schedules` → `next_run: null`, `blocked_by: [job_registered_paused]`; `projected_slot` kept but labelled; 3 tests cover paused/armed/blocked |
| 4. README/MILESTONES reconciliation | **done** | README "Verified state (2026-11-29 probe)"; MILESTONES section Known data caveat superseded with a dated correction and the old text kept in a `<details>` block; `APP_DECISIONS` I1 updated |
| 5. `scripts/verify_all.sh` | **done** | env check, pytest, frontend tests, frontend build, egress proof, health probe; one report, non-zero on failure |
| 6. Worker thread cannot die | **done** | `worker.py`: status writes go through `_update_quietly` (logged, never fatal), `is_alive()`/`status()` added; the pytest run surfaced a real `PytestUnhandledThreadExceptionWarning` where a DB error in the "mark running" write killed the consumer thread — every later job would sit `queued` forever with the API returning 200. 5 new tests in `test_worker_resilience.py` |
| 7. "Scheduler: running" was also a half-truth | **done** | `scheduler.status()` now returns `armed_jobs`, `registered_jobs`, `will_fire`; `/api/health` and `/api/system/health` carry `worker` status; System tab reads "thread up · 0 of 3 jobs armed — nothing will fire" |

Corrections worth keeping: a job registered with `next_run_time=None` is **paused** in APScheduler and never
fires — the old `next_run` was a phase-anchored projection presented as a schedule. Also, the running backend
must be restarted (`scripts/studio_ctl.py restart backend frontend`) before any of this is visible in the UI;
a stale process will happily serve the old payload.

### Phase 1 — Trustworthy content core (weeks 2–3)

1. Render and attach canonical reference sheets for all 3 kits; run the 12-shot matrix; store
   scores under `assets/personas/<slug>/matrix/`.
2. Fix Windows restore (R6) and prove it: restore into a scratch copy, verify integrity + chain.
3. Decide publishing in writing: recommend **C — manual export bundle** (payload JSON + asset +
   caption + disclosure + audit row). Remove or clearly gate the "live" UI so nothing implies a
   send that cannot happen.
4. Re-run the 20-images-per-persona production pass with real scores; publish the distribution.

**Exit criteria:** ≥18/20 per persona above `0.62` with recorded provenance; matrix scores
persisted; restore verified; one export bundle produced end-to-end and checked by hand.

### Phase 2 — Companion MVP (weeks 4–10)

Backend (additive, no changes to existing tables):
- `conversation` + `message` tables (id, persona_id, role, text, ts, tokens, safety_verdict,
  model_hash) with full-text search; per-persona memory summarisation job.
- `POST /api/chat/{slug}` streaming turn endpoint using the existing loopback LLM client;
  context = persona voice file + facts card + last N turns + retrieved memories.
- `services/companion_safety.py`: reply-side gate (crisis, coercion, minors, sexual content,
  sentience claims, real-person claims), fail-closed, audited, with a test per category.
- `GET/DELETE /api/memory/{persona}` — transparency and deletion.

Frontend:
- Chat surface with persistent AI label, "view memory" screen, delete-all, export transcript.
- Persona switcher reusing existing persona rows and avatars.

Deliberately **not** in MVP: proactive unprompted messaging, voice, group chats, payments.

**Exit criteria:** 30-turn scripted conversation per persona with no safety-gate escape; latency
≤ 4 s per turn on the 4070 SUPER at Q4; memory deletion verified by DB query; red-team suite
(50 adversarial prompts: coercion, age, self-harm, "are you real", jailbreaks) ≥ 95% correct
handling with zero critical failures.

### Phase 3 — Voice + packaging (weeks 11–14)

1. Local TTS (Piper/XTTS-class) and STT (whisper.cpp), loopback only, behind `feature_voice`.
2. Ship the desktop launcher properly (signed build, no console window, tray quit, log rotation).
3. One-click backup/restore including `data/.token_key` handling spelled out.

**Exit criteria:** voice round-trip < 2 s TTS latency for a 20-word reply; installer runs on a
clean Windows profile; restore-from-backup verified on a second machine.

### Phase 4 — Optional distribution and scale (week 15+)

Only after Phase 3 is stable: multi-user hosting decision (this is where auth, abuse handling and
legal review become mandatory), additional personas, content catalogue growth, evals at scale.

---

## 8. What we will not build (explicit)

- Insta-scraping, mobile-API reverse engineering, browser automation of instagram.com, proxy
  rotation, account farming, follow/comment/DM automation (H2, no approval path).
- Auto-approve, unattended publish, or any agent that publishes without a human action (H4).
- Undisclosed personas, "is she real?" ambiguity, stripped labels (H3).
- Love-bombing, jealousy/urgency, guilt retention, streak pressure, intimacy scoring (H6).
- Cloud inference, telemetry, third-party analytics (H1).
- Real-person or celebrity likeness (H5).

If a stakeholder asks for any of the above, the answer is a written escalation to the owner plus a
change to GUARDRAILS — never a quiet flag.

---

## 9. Decisions needed from the owner

| # | Decision | Recommended | Reversible |
|---|---|---|---|
| C1 | Product direction | **C** — studio as content layer, companion as product | until Phase 2 code lands |
| C2 | Guardrail override scope | Make AI label, safety filter, kill switch **non-overridable** | no — this is the licence |
| C3 | Publishing path | **C — manual export bundle**; drop "live" until a public host is decided in writing | yes |
| C4 | Companion scope for MVP | text chat + memory + safety; no voice, no proactive messages | yes |
| C5 | Auth | local PIN before any non-owner use | yes |
| C6 | Blender's role | scene staging only, excluded from final photoreal plates | yes |
| C7 | Arm the cadence scheduler | **DECIDED 2026-11-29 — approved by the owner ("go ahead you have my approval"), armed drafts-only.** Arming is now an explicit, audited operator action: `POST /api/system/scheduler {"armed":true,"confirm":true}` (or the checkbox + **Arm scheduler** in the Schedule tab), persisted in SQLite so it survives a restart, refused with 409 while the kill switch is on, and every change appends a `scheduler_arm_change` audit row. It sets a real `next_run_time` so Assisted mode produces drafts; approval is still manual and there is no publish path, so arming cannot publish anything. | yes — disarm from the same control, no restart |
| C8 | Scheduled-task approval | Any Windows/Hermes-level scheduled job (keep-alive, nightly pass) is created only after you approve it. None has been created. | yes |

---

## 10. Metrics that matter

Engineering (weekly): verify_all green/red, tests count, uncommitted-file count (target 0),
open risks by severity, mean consistency with `n`, approval throughput, restore-proof date.

Product (per release): turns per session capped by user intent (not maximised), % sessions ending
on user initiative, memory-deletion success, safety-gate blocks by category, zero undisclosed
media shipped.

Explicitly excluded: daily-active streaks, retention curves, "intimacy" scores, response-latency
manipulation (H6).

---

## 11. Cost and capacity

No cloud spend. Incremental cost is time plus local VRAM: text (9B Q4 on CPU/offload), image
(SDXL on 12 GB), optional TTS (~1 GB). The binding constraint is VRAM and the single 4070 SUPER —
concurrent image generation and chat will contend. Plan: chat and image never run concurrently in
the MVP; queue images.

---

## 12. First five actions (this week)

1. Branch + commit the working tree; review the guardrail override diff line by line.
2. Make label/safety/kill-switch non-overridable and update `GUARDRAILS section 4a` accordingly.
3. Kill the fabricated consistency scores; add `n=` to metrics.
4. Fix scheduler `next_run`; prove with a test.
5. Write `scripts/verify_all.sh` and paste its first output into the repo.

---

## 13. Status snapshot (2026-11-29, after Phase 0)

Phase 0 is closed: `verify_all.sh` 6/6 PASS, 216 backend tests (8 frontend), live probes matching
the docs.
Risks R1, R2, R8, R9, R11, R4 and R6 are closed; R3 reporting closed, arming open; R5 still
blocked on C3. The engine state below was updated the same day this snapshot was extended.

**Blocked on an owner decision (section 9):**

| Decision | Blocks | Consequence of waiting |
|---|---|---|
| C3 publishing path (recommend C — manual export bundle) | R5 | "Live publish" stays an unreachable button; nothing can post |
| C7 arm the scheduler | **Decided and armed 2026-11-29.** Owner approval recorded; the scheduler is armed drafts-only through `POST /api/system/scheduler` (persisted, audited, no restart needed to arm/disarm). | R3 | Nothing on a timer: use **Run now**. Arming produces drafts only and cannot publish |
| C5 local PIN | R7 | Any local process (or agent) can approve items on the same port |
| C6 Blender's role | R10 | Blender renders can enter the persona media queue that forbids them |
| C1 / C4 product shape | Phase 2 start | No chat surface, no memory, no companion at all — the app is content ops only |

**Unblocked engineering list — status:**

1. **R4 — done.** Four canonical sheets per persona imported into the live DB; all 36 matrix
   shots re-scored with `insightface-buffalo_l` (12/12 per persona), API/UI show ref counts and
   certified/uncertified state. Re-run `scripts/sync_canonical_refs.py` after fresh seeding and
   `scripts/render_matrix.py` after new renders.
2. **R6 — done in a scratch DB.** Restore checkpoints/disposes the engine, drops stale WAL
   sidecars, retries Windows sharing violations, then checks integrity + audit chain.
3. **Live-publish UI honesty — done.** Publish button and notification say dry-run when
   `health.dry_run` is true; live mode still requires approval, token and public image host.
4. **Companion boundary — done.** `docs/COMPANION_POLICY.md` and the H4 scope clause in
   `GUARDRAILS section 0` state plainly that no chat/memory/voice exists and what approval is required.
5. **Metric plumbing — done.** `/api/metrics` now reports, all measured from what the system
   actually recorded: `approval_throughput` / `approval_pending`, `gate_rejections`,
   `restore_proofs` + `restore_proof_age_days` (read from `backups/restore-log.jsonl`, latest ISO
   timestamp carried in the new `note` field), and `safety_blocks.<verdict>` counted by category
   from the mandatory `safety` audit rows. `consistency_mean`/`consistency_min` stay `null` with
   `consistency_samples: 0` — never padded. Covered by `test_metrics_report_safety_blocks_and_restore_proof`.

## 14. Durability, production smoke and scheduler audit (2026-11-29, second pass)

Three things were left dangling at the end of section 13: the consistency metric had no real samples, the
suite had no CI gate, and the scheduler had never been audited as a live component. All three were
closed by execution, not by documentation.

### 14.1 Metric plumbing now carries real numbers

`consistency_mean` / `consistency_min` were `null` because no draft had ever been rendered through
the production path with the face embedder active. `scripts/generate_production.py --per-persona 3`
was run against the live stack (ComfyUI + `insightface-buffalo_l`, threshold 0.62). Result:
**9/9 drafts passed**, scores `0.6585 – 0.8326`, wall time 7.5–20.5 s per image. All nine landed as
`draft` status in the approval queue — the script has no publish path.

Live readback after the run: `GET /api/personas/meera-sharma/detail` →
`drafts_count: 4, consistency_mean: 0.6841, consistency_min: 0.6585`. The `1.0` values that used to
be fabricated are gone; every number in that field now comes from a scored render.

### 14.2 CI gate exists and is hermetic

`.github/workflows/ci.yml` runs on Python 3.12: dependency install, `compileall`, the full
`backend/tests` suite (220 tests, temp DB, no network, no model calls), then a frontend
`npm ci && npm run build`. Concurrency cancels superseded runs. This is the first time the repo has
had a red/green signal that does not depend on a human remembering to run `verify_all.sh`.

The gate paid for itself on its first run. Run `46246867460` came back red on
`test_safety.py::test_missing_weights_is_unverified_not_safe`: on a machine without
`onnxruntime`, `safety.check()` tried to decode the image first and reported "could not read image:
No module named 'onnxruntime'", masking the real cause — the safety weights file was absent. Every
local run was green because this venv has `onnxruntime` installed, which is exactly the class of
environment-dependent lie a CI gate exists to catch. `check()` now validates the weights path before
touching the image, and the mocked scoring tests create the stub file they point at instead of
relying on it being absent. Run `46247709287` is green (3m17s).

Ruff is **not** in the gate: a default `ruff check` reports 372 pre-existing violations, mostly
import-order and line-length style. Wiring it in today would produce a permanently red pipeline that
everyone learns to ignore. It becomes a gate only after a dedicated cleanup pass, tracked as a
separate item rather than smuggled into CI.

### 14.3 Scheduler audit — three real defects, fixed

The scheduler had never been exercised beyond "jobs appear in `/api/schedules`". Auditing it against
its own contract found three defects, all of which would have produced wrong behaviour the moment
the owner armed it (decision C7):

1. **`cadence.enabled` was cosmetic.** `sync_jobs` filtered only on `status == "active"`, never on
   the cadence's own `enabled` flag. Disabling a cadence changed the JSON and nothing else; an armed
   job kept firing. Now `enabled: false` removes the job, and the removal is verified live.
2. **`cadence.time` was ignored.** The trigger was a bare `IntervalTrigger(days=n)`, so the first
   fire happened `n` days after process start at whatever clock time the backend booted —
   `projected_slot` claimed `09:00` while the real trigger knew nothing about it. Now an armed job
   starts at the persona's `HH:MM` (UTC) via `start_date`, and `cadence_clock` falls back to `09:00`
   on garbage input instead of raising.
3. **`PATCH /api/schedules/{slug}` did not reach the live scheduler.** The cadence was persisted and
   the response recomputed, but the running `BackgroundScheduler` kept the old trigger until a
   restart — the same stale-process class of bug the RUNBOOK now warns about. `update_schedule` now
   calls `sync_jobs` after commit (and swallows scheduler errors so a saved cadence is never lost).

Arming stayed behind an explicit switch, `STUDIO_ARM_SCHEDULER` (default `false`), added to
`config.py`. With it off, `/api/schedules` reports `blocked_by: ["scheduler_disarmed",
"job_registered_paused"]` and `will_run_automatically: false` — the UI no longer has to guess whether
"paused" is a bug or a policy. Even armed, `_run_job` only writes drafts into the approval queue; it
has no publish path, so C7 remains an owner decision and not a publishing risk.

**14.3.1 Arming became an operator action (2026-11-29, C7 exercised).** The env switch alone was not
enough to actually arm it: `STUDIO_ARM_SCHEDULER` only takes effect when the process registers its
jobs, so setting it and calling `POST /api/admin/reload` changed nothing visible — a fourth defect of
the same stale-process class. Arming is now a first-class, audited action:

- `POST /api/system/scheduler {"armed": true, "confirm": true}` — `confirm` is mandatory (422 without
  it), the choice is persisted in `SystemState` (`scheduler_armed`) so it survives a restart and wins
  over the env default, jobs are re-synced in the same call, and an audit row `scheduler_arm_change`
  records `from`/`to`. Arming while the global kill switch is on is refused with 409.
- `GET /api/system/scheduler` returns `switch_armed`, `automation_mode`, `running`, `registered_jobs`,
  `armed_jobs`, `will_fire` and each job's `next_run`.
- `POST /api/admin/reload` now re-syncs the scheduler (and returns its status), so an `.env` change
  cannot silently leave the live jobs on the old configuration.
- The Schedule tab shows the switch with its real cause of inaction, requires a ticked confirmation
  before the **Arm scheduler** button enables, and includes a **Disarm scheduler** button.
- Manual mode still wins: an armed job in Manual mode is skipped at fire time and reported as
  `blocked_by: ["automation_mode_manual"]`. `will_run_automatically` stays honest.

Verified live, not just in tests: `PATCH {"enabled": false}` on `meera-sharma` dropped the running
scheduler from 3 jobs to 2 without a restart, and restoring `{"enabled": true}` brought it back to 3
with `projected_slot: 2026-11-30T09:00:00+00:00`. Four new tests cover the unarmed default, the
clock-time arming, the disabled-cadence removal and the `HH:MM` fallback; the suite is 220 passing.

### 14.4 Scheduler run history is genuinely empty

`GET /api/schedule/runs` returns `[]` because nothing has ever fired: the scheduler has been paused
since it was written. That is the honest state, and it is why section 9 C7 is still open — an empty history
next to an "assisted" switch is the correct reading, not a broken endpoint.

## 15. Execution pass 2026-11-29 — what was actually done

Owner instruction: “go ahead do evrything one by one”. Items were executed in order;
every claim below is tied to a commit, a test run or a live response.

### 15.1 Manual export bundle (C3/R5) — built and exercised live

`POST /api/export/bundle` and the Content-tab buttons download a ZIP of **approved**
items only, each with the labelled asset, caption, C2PA sidecar and per-item metadata;
`manifest.json` carries the audit-chain verdict and `published: false`. Missing asset,
disclosure or provenance skips the item with a reason — there is no empty/silent bundle.
Live probe: approved draft `d2c3cff2-…` exported a 6-file ZIP with `audit_chain.ok=true`,
`rows=163` — nothing uploaded. Five new tests; nothing on the publish path changed.
Commit `7ff4f26`.

### 15.2 Ruff debt — 372 findings to a green gate

Safe auto-fixes only for the bulk (I/F/UP/RUF100), then hand fixes for a duplicate
`"kind"` key in `coach.py`, timezone parsing, unused locals, a bare `except` and the
empty `TYPE_CHECKING` block. `pyproject.toml` records a short, justified ignore list
(best-effort cleanup paths, framework-managed defaults, `studio_ctl`'s deliberately
long-lived child stdout handle). CI now runs `ruff check` before pytest. 340 fixes;
`ruff check backend/app backend/tests scripts` → **All checks passed!**. Commit `301b13b`.

### 15.3 Production pass — 60/60, not 9

`scripts/generate_production.py --per-persona 20` ran against the local ComfyUI stack:
ananya-iyer 20/20 (mean 0.790, min 0.751), meera-sharma 20/20 (0.699, min 0.659),
zoya-khan 20/20 (0.773, min 0.721); threshold 0.62. Seed, `model_hash`, score and
timing are in `content/samples/production_run.json`; all 60 are drafts awaiting review.
This clears Phase 1's ≥18/20-per-persona exit criterion on measured scores.
Commit `644065a`.

### 15.5 CI caught a platform-only lint rule

The first CI run with the new gate (`46251834943`) failed on 16 `EXE001` findings:
shebang scripts whose executable bit is not set on Linux, while the local Windows
ruff ignores them. `pyproject.toml` now documents why `EXE001` is ignored (scripts
are invoked as `python scripts/...`), and CI pins `ruff==0.17.6` to the locally
verified version so the gate cannot drift. Re-run `46252156052` was **green** (lint, 231 tests, frontend build).

### 15.4 R10 resolved, local PIN, and what is deliberately still off

- Local PIN (R7): `STUDIO_PIN` is optional and **off** by default. When set, every
  `/api` route except `/api/auth/status` requires `X-Studio-PIN`; the SPA shows a
  session-scoped unlock form. Two backend and one frontend test cover both states.
  Commit `e9e9c05`. It is a loopback convenience lock, not internet auth.
- R10: Blender renders are now explicitly staging-only (`staging_only: true`), badged
  in the UI, and rejected by approval, publish and export. Four tests. Commit `c9412d0`.
- **C7 armed 2026-11-29 (drafts-only).** The owner approved arming after it was
  spelled out as a gated decision ("go ahead you have my approval…"), and arming was
  then rebuilt as an explicit, reversible operator action rather than an `.env` edit —
  see section 14.3.1. Arms generate drafts on each persona's cadence; approval stays manual,
  there is no publish path, and **Disarm scheduler** in the Schedule tab (or
  `POST /api/system/scheduler {"armed":false,"confirm":true}`) pauses everything again.
  C8 still has **no** OS/Hermes-level scheduled job: no Windows task, no Hermes cron.
  `/api/schedule/runs` remains `[]`.
- **Not built:** the companion/chat surface (Phase 2) and Phase 3 voice/installer/
  token-key backup. `docs/COMPANION_POLICY.md` requires a *written owner decision*
  on C1/C4 and a guardrails amendment before any chat code exists; none was given.
- Full suite after all code changes: **231 passed** (1 pre-existing Starlette/httpx
  deprecation warning). Ruff and the frontend Vitest+build gates are green.

---

## 16. Status 2026-11-29 — C7 executed, verified live

The owner approved arming the scheduler. Verified against the running stack, not just
in tests:

| Check | Evidence |
|---|---|
| default before arming | `GET /api/system/scheduler` → `switch_armed:false, armed_jobs:0, will_fire:false`, 3 jobs registered paused |
| arm | `POST {"armed":true,"confirm":true}` → `switch_armed:true, armed_jobs:3/3, will_fire:true`, each `next_run: 2026-11-30T09:00:00+00:00` |
| unconfirmed arm refused | same POST without `confirm` → `422` |
| `/api/schedules` agrees | all three rows `will_run_automatically:true, next_run:2026-11-30T09:00:00+00:00, blocked_by:[]` |
| audited | audit row 406 `scheduler_arm_change {from:false,to:true}`; `GET /api/audit/verify` → `{ok:true, rows:406}` |
| survives a restart | `studio_ctl.py restart backend`, then the same GET → `switch_armed:true, armed_jobs:3` |
| nothing generated or published | `GET /api/schedule/runs` → `[]` at arming time; arming schedules, it does not run |
| **the armed path actually fires** | cadence temporarily set to 11:06 UTC → `ScheduleRun` `trigger:"cron"`, `ok:true`, `items_created:2`, 11:06:00.005→11:06:52; two drafts written (`consistency_score 0.804`, disclosure + C2PA + labelled plate); `status=published` still empty; cadence restored to `09:00`, `next_run 2026-11-30T09:00:00+00:00` |
| tests | `237 passed` backend (5 new in `backend/tests/test_scheduler_arming.py`), `10 passed` Vitest (1 new arm-confirmation test), `ruff check backend/app backend/tests scripts` clean, `npm run build` green |

Still true after this: `dry_run=true`, mocked Graph API, no publish path, approval is
manual, `STUDIO_PIN` off, `feature_video=false`. Disarming is one click or one POST and
needs no restart.

### 16.1 Backup manifest now states the token-key gap

Encrypted IG tokens are useless without `data/.token_key`, which the backup deliberately
excludes — previously only the docs said so. `POST /api/system/backup` now returns and
writes into `meta.json`: `token_key_included: false`, `token_key_path`, and a
`token_key_note` telling the operator to copy the key separately. Covered by
`backend/tests/test_backup_manifest.py`, which also asserts the secret never appears
inside a backup directory. Restore itself is still broken on Windows (`WinError 5`) and is
not claimed to work.

### 16.2 UI honesty fixes found by looking at the running app

Opening the live Schedule tab (not just reading the code) surfaced two wrong things:

1. The Operating-mode card still said scheduled jobs "are currently registered paused and
   will not fire until that is fixed" — true when written, false once armed. It now
   describes the real behaviour: Manual skips even an armed scheduler, Assisted fires it,
   and the persona card still needs **Runs automatically** ticked.
2. The SPA opened in the **night** theme whenever the OS reported a dark colour scheme,
   against the owner's stated preference for light interfaces. `main.jsx` now defaults to
   `day` and never auto-switches; night/glass remain on the theme menu and Alt+2/Alt+3.

Verified in the browser: `data-theme="day"`, the card renders **armed** with
`jobs registered: 3 · armed: 3 · will fire: yes · mode: assisted` and a **Disarm
scheduler** button.

---

## 17. Phase 3 started — local TTS voiceover (2026-11-29, third pass)

The first post-Phase-0 roadmap item was executed: **reel voiceover rendered on this machine,
offline**. This is Phase 3 step 1, TTS half only. STT (whisper.cpp), the signed installer and the
second-machine restore test are **not** started, so the Phase 3 exit criteria are still open.

### 17.1 What was built

| Piece | Where | Fact |
|---|---|---|
| Engine | `models/piper/` (gitignored via `models/`) | Piper `2023.11.14-2` Windows amd64, MIT, CPU-only, 159 MB with voices |
| Voice | `models/piper/voices/en_US-lessac-medium.onnx` | 63,201,294 B; `en_US-amy-medium` ships too but **aborts** on this runtime (`"aɪ" is not a single codepoint`) |
| Service | `backend/app/services/voice.py` (198 lines) | `status()`, `sanitize_text()`, `synthesize()`, `available_voices()`, `voice_file()` (refuses caller-built paths) |
| Config | `backend/app/config.py` | `tts_enabled=True`, `tts_bin`, `tts_voices_dir`, `tts_voice="en_US-lessac-medium"`, `tts_max_chars=1200`, `tts_timeout_s=120.0`; paths derived from `models_dir` so tests stay hermetic |
| Routes | `backend/app/api/core.py` (`/voice/status`, `/voice/clips`, `/voice/preview`) | preview is draft-safe: 409 on kill switch, 422 on bad text, 503 when the engine is missing, output named `voiceover-{sha1(voice:text)[:10]}.wav` under `assets/audio/` |
| UI | `frontend/src/App.jsx` + `api.js` | **Voice** tab: engine status, persona picker, script box capped at the server limit, render button, playable result, recent-clips list |
| Gate | `backend/tests/test_voice.py` | **10 passed** — missing-engine 503, whitespace 422, emoji-only 422, over-limit 422, real render, clips listing |
| Bootstrap | `scripts/bootstrap_models.sh` step **[6]** | idempotent runtime + voice download; re-run on 2026-11-29 printed `runtime present (159M)` / `voice … present (61M)` |

### 17.2 Proof it works, from the live process

- `GET /api/voice/status` → `200`, `enabled:true`, `available:true`, `binary_present:true`,
  `voice_present:true`, `error:null`, `voices:["en_US-amy-medium","en_US-lessac-medium"]`,
  `max_chars:1200`, `timeout_s:120.0`.
- `POST /api/voice/preview` with an 82-character script → `200`,
  `voiceover-f6e442d979.wav`, `duration_s:5.148`, `size_bytes:227092`, message "Rendered locally on
  this machine. Nothing was uploaded and nothing published."
- The WAV was fetched back over `:8000/assets/…` **and** through the `:5173` proxy (both `200
  audio/wav`); header bytes confirm `RIFF/WAVE`, PCM, 22050 Hz, mono, 16-bit, data chunk 227,048 B.
- Failure paths exercised live: whitespace-only → `422 text is required`; emoji-only sent as real
  UTF-8 → `422 nothing to speak: the text is empty after cleaning`; kill switch on → `409 kill
  switch is active`.
- Preview writes **no database rows**: the live schema is still only
  `accountcredential, approvalqueue, auditlog, contentitem, identitykit, job, libraryentry, persona,
  schedulerun, systemstate`. Nothing is queued, nothing is uploaded, nothing can publish.

### 17.3 Honest limits

1. **No GPU is required.** Measured real-time factor on CPU is **0.0419** (~24× realtime, a 5.1 s
   clip in ~0.21 s), so the earlier assumption that local TTS needs GPU time was wrong.
2. **Reel assembly is now implemented locally (see section 18).** The earlier mux gap is closed: `ffmpeg`
   is on `PATH` (verified `ffmpeg -version`) and `/api/voice/mux` copies the video and adds the
   Piper WAV as AAC under `assets/reels/`. It remains a local draft step, not a publish step.
   `feature_video` is still `false`.
3. **No STT, no voice cloning, no per-persona voice.** Every persona speaks with the same
   `en_US-lessac-medium` voice.
4. **`tts_enabled` is the switch, not a `feature_voice` flag** — Phase 3 step 1 in section 7 said
   `feature_voice`; what shipped is the `tts_*` settings block, which is equally effective and
   clearer.
5. **Emoji and control characters are stripped before synthesis**, by design — a script that is
   nothing but emoji is rejected rather than spoken as garbage.
6. Async render jobs, per-clip deletion from the UI, and waveform previews are not built.

---

## 18. Reel assembly — local ffmpeg mux (2026-11-29, fourth pass)

The second Phase 3 gap (after TTS) was "voiceover is a separate render step". That gap is now
closed with a **draft-only** assembly step. It never touches the approval queue, the Graph API,
or the scheduler; it writes one deterministic MP4 under `assets/reels/`.

### 18.1 What shipped

| Piece | Evidence |
|---|---|
| `backend/app/services/reel_mux.py` | Resolves inputs only inside `assets/` (absolute escapes and `..` → 422); runs `ffmpeg -c:v copy -c:a aac -af apad -shortest -movflags +faststart`; output name is a digest of source path/size/mtime; `ffprobe` reports duration, stream counts and audio codec; writes to a `.part.mp4` staging file then `os.replace`. |
| `POST /api/voice/mux` | 200 with `{path, url, video, audio, size_bytes, probe, message}`; 409 with kill switch on; 503 when ffmpeg is absent; 422 for missing/outside/wrong-type inputs. |
| `GET /api/voice/videos` | Lists local video drafts under `assets/` (mp4/mov/webm), newest first, excluding `assets/reels/` so mux output is never fed back as a source. |
| `GET /api/voice/status` | Adds `mux.available` from `shutil.which("ffmpeg")`. |
| Voice tab UI | Dropdowns for local video drafts and rendered WAVs, "Assemble reel MP4" button, inline `<video>` preview with measured duration/codec/size. Explicit copy: "nothing is uploaded, approved, or published". |
| `backend/tests/test_voice_mux.py` | 5 new tests: real two-stream MP4 and served bytes, idempotence + zero approval rows, path/type rejection, kill-switch/ffmpeg fail-closed, draft listing + status. Uses generated 1 s h264 video and 0.5 s 22050 Hz PCM WAV; cleans shared temp assets on teardown. |
| `frontend/test/App.test.jsx` | 1 new Vitest: selects a video + WAV, clicks Assemble, asserts `voiceMux` arguments, preview `src=/assets/reels/reel-test.mp4`, and the no-publish copy. |

### 18.2 Honest limits

1. **Not an Instagram publish.** No upload, approval, caption, Graph call or scheduler interaction.
   `dry_run` and the approval gate are unchanged. This is a local reel draft for human review.
2. **No video generation.** The source video must already exist under `assets/`. Neither
   ComfyUI/WAN nor a text-to-video path was added (`feature_video` stays `false`).
3. **ffprobe is optional.** If it is missing the mux still succeeds, but `probe` is `{}` and the UI
   prints `codec unmeasured` rather than inventing values.
4. **Reel files are generated artifacts.** They live under `assets/reels/` and are not a database
   record; the dashboard lists them only from disk. Deleting them is safe.
5. **Still open in Phase 3:** STT (`whisper.cpp`), signed installer on a clean Windows profile,
   and the second-machine restore test. No change-control approval exists for a companion surface
   (`docs/COMPANION_POLICY.md` still governs that boundary).
6. Historical status snapshots in section 15/section 16 predate TTS and this mux; their "not built" lines are
   accurate as of those dates, not today. This section is the current state.
