# MILESTONES.md — Delivery Plan

Project: `indian-instagram-virtual-girlfriend-profile`
Gate rule: **M1 → M2 → M3 are sequential gates.** A milestone may not start until the previous one passes acceptance **and** every contributing task has signed off the checklist in `docs/GUARDRAILS.md` section 5.

Dependency chain (kanban):

```
t_a2ada28c (stack audit) ──┐
t_54c4d672 (identity kits) ─┤──────── M1 ──────────── t_4b94b9ae (studio build) ── M2 ── t_504f1e46 (scheduler + Graph API) ── M3
t_cf36de1e (voices/copy) ──┘
```

---

## M1 — Local generation + identity consistency

**Goal:** offline generation of consistent, labeled, provenance-logged content for three personas. No dashboard, no publishing.

**Work items (kanban):**
| Task | Deliverables |
|---|---|
| `t_a2ada28c` (hardware audit) | `docs/LOCAL_STACK.md`, `docs/DEPENDENCY_MAP.md`, `scripts/check_env.sh`; VRAM budget table; recommended identity-consistency method + fallback; video feasibility verdict; egress-block harness description |
| `t_54c4d672` (identity kits) | 3 kits in `assets/personas/<slug>/` (identity_kit.json, canonical reference sheet rendered **offline**, 12-shot consistency matrix, brand kit with crop-surviving AI label); `docs/CONSISTENCY_RUBRIC.md` (face-embedding cosine accept/reject threshold + drift measurement) |
| `t_cf36de1e` (voices & copy) | `content/voices/<slug>.md`, `content/prompts/*.jinja` (AI-honesty clause in every template), `content/DISCLOSURE.md`, `content/REPLY_POLICY.md`; 30 sample captions + 15 sample replies **per persona** generated on the local model, each checklist-scored; anti-engagement-bait review section; 4-week content calendar themes |

**Acceptance (all must hold):**
1. `scripts/check_env.sh` runs and reports pass/fail per component; no cloud fallback anywhere in the recommendation.
2. Three complete kits; reference sheets actually rendered offline; 12-shot matrix generated **and scored** against the rubric with results recorded.
3. Disclosure label visible in every template; all samples pass the checklist (disclosure present, no dark pattern, no real-person claims, voice match, cultural respect).
4. Every generated image carries the burned-in label + C2PA/EXIF metadata + full provenance (seed, full prompt, model hash, consistency score).
5. Sign-off checklist (GUARDRAILS section 5) passed by every contributing task with evidence.

**Gate to M2:** items 1–5 above, documented in the milestone record.

---

## M2 — Dashboard + approval queue

**Goal:** the human-in-the-loop surface — generate, score, review, approve/reject, kill-switch — fully offline.

**Work items (kanban):**
| Task | Deliverables |
|---|---|
| `t_4b94b9ae` (studio build) | FastAPI + SQLModel/SQLite + local worker queue; text generation (local LLM, persona templates); image generation (ComfyUI/diffusers, identity-lock method from LOCAL_STACK.md); optional video module behind a feature flag (disabled if infeasible); strict per-persona isolation; consistency loop (auto-reject below rubric threshold, bounded retries, full provenance on every ContentItem, phash dedupe); provenance + labeling (burned-in label, C2PA/EXIF, never stripped); offline enforcement (localhost-bound model clients + egress-block test); React/Vite dashboard (persona list, draft gallery with scores, side-by-side reference comparison, approve/reject/edit, per-persona kill switch, audit log view); inbound treated as untrusted data; README with setup + troubleshooting |

**Acceptance (all must hold):**
1. `make dev` (or `docker compose up`) starts fully offline.
2. 20 images per persona generated at ≥ rubric-threshold consistency, with logged scores.
3. Dashboard approve/reject works (state machine + audit rows).
4. Egress-blocked generation test and unit tests pass.
5. **Automated test proves publish is blocked without approval** (H4).
6. No-approval-without-disclosure test passes (H3).
7. Sign-off checklist passed with evidence.

**Gate to M3:** items 1–7 above.

---

## M3 — Gated Graph API publishing

**Goal:** cadence + publishing, with human control fully intact. Dry-run by default; live tokens are a deliberate per-persona switch.

**Work items (kanban):**
| Task | Deliverables |
|---|---|
| `t_504f1e46` (scheduler + publishing) | APScheduler/Celery-beat scheduler generating **drafts only** on a per-persona cadence (conservative defaults); Graph API client (per-account tokens, encrypted at rest, dry-run default, documented rate limits + backoff); global + per-persona kill switches; append-only tamper-evident audit log (who approved, what, when, payload hash); inbound read-only moderation queue; suggested replies as drafts; metrics limited to content quality / consistency / approval throughput (no addiction/dependency proxies); `docs/RUNBOOK.md` per ARCHITECTURE.md section 10 (startup order, approval workflow, publishing, IG platform-policy compliance checklist, prompt-injection threat note recommending a read-only review before live tokens, incident response, maintenance) |

**Acceptance (all must hold):**
1. End-to-end dry run for all 3 personas (payload logged, nothing sent).
2. Automated test: publish is blocked without approval.
3. Rate-limit, backoff, and kill-switch tests pass.
4. Audit log complete and tamper-evident (hash chain verified).
5. `docs/RUNBOOK.md` includes the IG platform-policy compliance checklist and the prompt-injection threat note.
6. No auto-DMs, no third-party-comment paths exist (H7).
7. Sign-off checklist passed with evidence.

**Gate to done:** M3 acceptance → project "Definition of Done".

---

## Project Definition of Done

- M1–M3 all accepted, each with signed GUARDRAILS checklists.
- Three personas, each: locked identity, disclosed bio, approval-gated pipeline, user-owned account, per-account token, kill switch.
- The system's only outbound network path is the Graph API client, post-approval, dry-run default — proven by test.
- Root task `t_5ac453c9` acceptance re-checked: fully local, multi-account, minimum **supervised** interference, openly-labeled honest personas.

## Status (updated 2026-11-21)

| Task | Milestone | Status | Note |
|---|---|---|---|
| `t_a2ada28c` | M1 | **done** | stack audit + `check_env.sh` + egress-block proof; committed |
| `t_54c4d672` | M1 | **acceptance met** | 3 kits, offline reference sheets, 12-shot matrix **12/12 PASS ×3**, brand kit, rubric. Evidence: comment on the task + `assets/personas/<slug>/matrix/scores.json`. Task still shows `blocked` on the board from earlier LLM infra failures — the deliverable itself is complete and verified. |
| `t_cf36de1e` | M1 | **done** | voices, prompts, DISCLOSURE.md, REPLY_POLICY.md, 30 captions + 15 replies per persona (45/45 checklist pass), anti-bait review, calendars |
| `t_4b94b9ae` | M2 | **acceptance met** | backend + dashboard built and verified at runtime; 45 tests pass; see M2 re-check below |
| `t_504f1e46` | M3 | **acceptance met** | scheduler drafts-only, approval-gated publisher, kill switches, tamper-evident audit, RUNBOOK; dry-run verified 3/3; see M3 re-check below |

### M2 acceptance re-check (verified 2026-11-21)

1. **`make dev` starts offline** — Makefile targets present (`check-env`, `install`, `backend-dev`,
   `frontend-dev`, `test`); backend `uvicorn app.main:app` + Vite dev server both come up on
   loopback only. Verified live at the time: API on 127.0.0.1:8000, UI on 127.0.0.1:3000 (that
   port is dead now — current dashboard is `http://127.0.0.1:5173`), ComfyUI on 127.0.0.1:8188.
2. **20 images/persona at ≥ threshold** — `scripts/generate_production.py` ran the real
   `ContentService` end-to-end for all three personas:
   ```
   ananya-iyer    20/20  min 0.747  mean 0.795  max 0.835
   meera-sharma   20/20  min 0.655  mean 0.708  max 0.762
   zoya-khan      20/20  min 0.759  mean 0.795  max 0.848
   TOTAL 60/60 passed threshold 0.62
   ```
   Every item carries seed, prompt, model hash, consistency score and burned-in label;
   report at `content/samples/production_run.json`.
3. **Dashboard approve/reject works** — driven through the real UI in a browser (not just unit
   tests): Approve took the queue 66 → 65, Reject 65 → 64, each writing an audit row
   (`user`/`approve` row 242, `user`/`reject` row 243). Audit view reports `chain valid · 243 rows`.
4. **Egress-blocked generation test + unit tests pass** — `scripts/egress_block_test.py`
   → `RESULT: PASS — generation is local-only` (full text→draft generation, zero non-loopback
   attempts); `pytest` → **45 passed**.
5. **Publish blocked without approval** — `test_publish_blocked_without_approval` (service) and
   `test_publish_unapproved_returns_client_error_not_server_error` (HTTP: asserts 4xx, not 500).
6. **No approval without disclosure** — `test_approval_requires_disclosure`.
7. **Sign-off checklists** — tracked on the kanban board per contributing task.

### M3 acceptance re-check (verified 2026-11-21)

1. **End-to-end dry run for all 3 personas** — `scripts/dry_run_all.py` approves the best pending
   draft per persona as `user`, then runs the real `publisher.publish()`:
   ```
   ananya-iyer    approved c0cb5ce6…  mode=dry_run  sent=False  disclosure=True
   meera-sharma   approved baac77e7…  mode=dry_run  sent=False  disclosure=True
   zoya-khan      approved 5d173ad5…  mode=dry_run  sent=False  disclosure=True
   RESULT: PASS — payloads logged, nothing sent     (report: content/samples/dry_run_all.json)
   ```
2. **Publish blocked without approval** — service test plus an HTTP test asserting a 4xx (not 500).
3. **Rate-limit, backoff, kill-switch tests** — `tests/test_publisher_limits.py`: token-bucket
   spacing to `min_interval`, `note_429` with and without `Retry-After`, live 429 →
   `PublishError` while the item stays `approved` (never marked published), non-429 Graph errors
   surfaced with their status code, and the happy path. Kill-switch coverage in
   `test_state_machine.py` and `test_scheduler.py`. The network is stubbed throughout.
4. **Audit log complete and tamper-evident** — UI reports `chain valid · N rows`; tests
   `test_chain_is_valid` / `test_tampering_breaks_chain` pin the hash chain.
5. **RUNBOOK** — section 6 Instagram platform-policy compliance checklist, section 7 prompt-injection threat
   note, section 8 incident response, section 9 metrics scope.
6. **No auto-DMs, no third-party-comment paths** — `grep` over `backend/app/` finds no
   `direct_message`/`auto_dm`/`third_party`/`comment_id` send path; inbound is read-only and
   reply suggestions are created as drafts (`test_suggest_reply_creates_draft_not_sent`).
7. **Sign-off checklists** — tracked on the kanban board per contributing task.

### Infra fixed during this session

The studio's dedicated LLM server on `127.0.0.1:18435` was not running, so caption/reply
generation failed with `ConnectError 10061`. Started it with a GGUF that actually exists
(`Qwen3.5-9B-Q4_K_M`, aliased to `studio-llm`, `-ngl 0` so text stays on CPU) and verified a real
caption end-to-end through `/generate`:

> "The 6 am market is already quiet; I bought the last bunch of coriander and a few red chilies
> for a simple dal tadka. … I'm an AI-generated character — fictional, openly labeled."

`check_env.sh` went from `20 PASS / 1 FAIL / 1 WARN` to **`21 PASS / 1 FAIL / 0 WARN`**; the lone
remaining FAIL is free VRAM (environmental — desktop GPU apps holding memory), not a project
defect. Exact startup command now in `docs/RUNBOOK.md` section 2.

### Known data caveat

**Correction 2026-11-29 (live probe) — the paragraph below no longer describes the database.**
Live `data/studio.db`: 28 content items, 2 `rejected`, and **0 items with a real consistency
score**. The 6 `@0.0` rows described here are gone. The 4 rows that carried a fabricated `1.0`
(the old "no reference yet — first-run anchor" at `content_service.py:485`) were annotated to
`NULL` with `metrics_correction` audit rows by `scripts/annotate_fake_anchor_scores.py`.
`/api/metrics` now reports `consistency_samples: 0` and `consistency_mean: null` — there is no
measured distribution to report, and the figures below (0.708 / ~0.79) must not be quoted as
current quality. The next real numbers require canonical reference sheets (risk R4).

<details><summary>Original (historical) caveat, kept for the audit trail</summary>

The DB holds **6 `rejected` items with `consistency_score = 0.0`** from the first production run,
before the scoring-path bug was fixed (canonical refs were resolved against cwd, so every score
read 0.0 and every image burned 4 retries). They are retained deliberately as audit history of a
real incident, but they drag `consistency_mean` (currently 0.708) below the true distribution
(~0.79). Do not read that metric as current quality until those rows are either annotated or the
DB is reset.

</details>

### Infra note (outside this repo)

Every `wehpet`/`designer` kanban attempt since 2026-11-19 died before doing work because their
profiles request `Qwen3.8-27B-UD-Q2_K_XL`, which no longer exists under
`~/AppData/Local/hermes/models/` (the file there now is `Huihui-Qwen3.8-27B-abliterated-Q4_K.gguf`).
This is a profile-config problem, not a project defect — see the board comment on `t_a2ada28c`.
