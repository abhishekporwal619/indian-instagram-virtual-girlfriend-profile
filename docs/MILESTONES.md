# MILESTONES.md — Delivery Plan

Project: `indian-instagram-virtual-girlfriend-profile`
Gate rule: **M1 → M2 → M3 are sequential gates.** A milestone may not start until the previous one passes acceptance **and** every contributing task has signed off the checklist in `docs/GUARDRAILS.md` §5.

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
5. Sign-off checklist (GUARDRAILS §5) passed by every contributing task with evidence.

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
| `t_504f1e46` (scheduler + publishing) | APScheduler/Celery-beat scheduler generating **drafts only** on a per-persona cadence (conservative defaults); Graph API client (per-account tokens, encrypted at rest, dry-run default, documented rate limits + backoff); global + per-persona kill switches; append-only tamper-evident audit log (who approved, what, when, payload hash); inbound read-only moderation queue; suggested replies as drafts; metrics limited to content quality / consistency / approval throughput (no addiction/dependency proxies); `docs/RUNBOOK.md` per ARCHITECTURE.md §10 (startup order, approval workflow, publishing, IG platform-policy compliance checklist, prompt-injection threat note recommending a read-only review before live tokens, incident response, maintenance) |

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
| `t_a2ada28c` | M1 | **done** | stack audit + `check_env.sh` (21 PASS / 0 FAIL) + egress-block proof; committed |
| `t_54c4d672` | M1 | **acceptance met** | 3 kits, offline reference sheets, 12-shot matrix **12/12 PASS ×3**, brand kit, rubric. Evidence: comment on the task + `assets/personas/<slug>/matrix/scores.json`. Task still shows `blocked` on the board from earlier LLM infra failures — the deliverable itself is complete and verified. |
| `t_cf36de1e` | M1 | **done** | voices, prompts, DISCLOSURE.md, REPLY_POLICY.md, 30 captions + 15 replies per persona (45/45 checklist pass), anti-bait review, calendars |
| `t_4b94b9ae` | M2 | in progress | backend + dashboard built; tests 32 passed; awaiting its own run to sign off |
| `t_504f1e46` | M3 | todo | needs M2 |

**M1 acceptance re-check:** items 1–4 hold (`check_env.sh` passes with no cloud fallback; three kits with
offline-rendered sheets; matrix scored and recorded at ≥ threshold; every matrix shot carries a
burned-in label + `.c2pa.json` sidecar + seed/prompt/model-hash provenance). Item 5 (signed
checklists per contributing task) is tracked on the kanban board.
