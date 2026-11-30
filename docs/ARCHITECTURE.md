# ARCHITECTURE.md — Disclosed Multi-Persona AI Studio

Project: `indian-instagram-virtual-girlfriend-profile` (this directory is the canonical project root)
Spec owner: @pm — kanban task `t_95e78e07`
Status: **Canonical spec v1.** Read `docs/GUARDRAILS.md` first — it is normative. If anything here conflicts with GUARDRAILS.md, GUARDRAILS wins.

## 1. Purpose

A fully-local, full-stack studio that manages **multiple openly-labeled AI character personas** (adult, fictional Indian women, age 23–30). Each persona has:

- its own consistent face/voice (locked `IdentityKit`),
- its own draft pipeline (isolated queue lane),
- its own Instagram Business/Creator account **owned by the user**,
- publishing **only** through the official Instagram Graph API, **only** after explicit human approval.

"Openly labeled" is the operating license for the whole project: every surface — bio, post, story, reply — makes clear the personas are AI-generated fictional characters. Anything that weakens that disclosure is out of scope (see GUARDRAILS.md section Rejected features).

## 2. Top-level principles (mirrors GUARDRAILS.md H1–H7; GUARDRAILS is normative)

1. Local inference only (LLM, image, video). Zero cloud calls, zero telemetry.
2. Official Instagram Graph API only; per-account tokens; no scraping / private APIs / browser automation / proxy rotation / account farming / ban evasion.
3. AI disclosure on every bio and every post/story; personas never claim to be human.
4. Human approval gate: nothing publishes, replies, or comments without an explicit user action. "Minimum interference" = batch-approve a queue, **not** unsupervised autonomy.
5. Adults, non-explicit, no real-person or celebrity likeness anywhere.
6. No dark patterns. Optimize for content quality and craft, not follower dependency.
7. No auto-DMs, no unsolicited comments on third-party posts. Inbound is read-only moderation input.

## 3. System topology (logical)

```
┌─────────────────────── USER'S MACHINE (offline; egress blocked by default) ───────────────────────┐
│                                                                                                  │
│  ┌──────────────────────────────────────────┐        ┌─────────────────────────────────┐        │
│  │ Studio Backend — FastAPI + SQLModel      │        │ Local model services (all      │        │
│  │ :8000                                    │        │ 127.0.0.1-only)                │        │
│  │  • REST API (persona, content, approval) │◄───────│  • Ollama/llama.cpp :11434     │ (text)  │
│  │  • worker queue (generation, scheduling) │        │  • ComfyUI :8188               │ (image) │
│  │  • approval-gate service                 │        │  • face embedder (InsightFace) │ (score) │
│  │  • Graph API client (dry-run = default)  │        │  • optional video svc (feature │        │
│  │  • inbound moderation intake (read-only) │        │    flag; off if infeasible)    │ (video) │
│  └──────────────────────────────────────────┘        └─────────────────────────────────┘        │
│        │                                        │                                             │
│        ▼                                        ▼                                             │
│  ┌──────────────────────┐          ┌──────────────────────────────────────┐                    │
│  │ SQLite (SQLModel)    │          │ assets/  — per-persona kits, refs,   │                    │
│  │ content DB + AuditLog│          │        generated media               │                    │
│  │ (append-only,        │          │ content/ — voices, prompt templates, │                    │
│  │  hash-chained)       │          │        DISCLOSURE.md, REPLY_POLICY   │                    │
│  └──────────────────────┘          └──────────────────────────────────────┘                    │
│        ▲                                                              │                         │
│  ┌────────────────────────────────────────────────────────────────────┴──────────┐           │
│  │ Dashboard — React/Vite :5173                                                 │           │
│  │ persona list • draft gallery w/ consistency scores • side-by-side reference │           │
│  │ comparison • approve/reject/edit • per-persona + global kill switch          │           │
│  │ • audit-log view • moderation inbox (read-only)                              │           │
│  └──────────────────────────────────────────────────────────────────────────────┘           │
└──────────────────────────────────────────────────────────────────────────────────────────────┘
                                   │
                                   ▼  HTTPS — the ONLY outbound path on the machine, and it fires
                        Instagram Graph API                 ONLY after explicit human approval
                     (per-account tokens, encrypted at rest;
                      dry-run mode is the default)
```

Key topology invariants:

- **Every model client binds to `127.0.0.1` only.** No model service accepts or makes external connections.
- **The Graph API client is the only outbound path in the system**, and it is gated: no token use, no request, without an approved `ApprovalQueue` row.
- **Dry-run mode is the default.** Publish requests log the exact payload to `AuditLog` but send nothing. Live tokens are enabled per-persona, deliberately.
- Exact models, VRAM budget, ports, startup order, and `scripts/check_env.sh` are specified by `docs/LOCAL_STACK.md` + `docs/DEPENDENCY_MAP.md` (task `t_a2ada28c`).

## 4. Data model

### 4.1 ERD

```mermaid
erDiagram
    Persona ||--|| AccountCredential : "owns exactly one (strict 1:1)"
    Persona ||--o{ IdentityKit : "versioned; one active"
    Persona ||--o{ ContentItem : "creates"
    ContentItem ||--o{ ApprovalQueue : "enters (latest governs)"
    ContentItem ||--o{ AuditLog : "state changes logged"
    Persona ||--o{ AuditLog : "subject of logged actions"
    AccountCredential ||--o{ AuditLog : "token uses logged"
```

```
Persona 1──1 AccountCredential      Persona 1──* ContentItem
Persona 1──* IdentityKit (ver)      ContentItem 1──* ApprovalQueue
AuditLog: append-only, hash-chained, references entities via (subject_type, subject_id)
```

### 4.2 Entity specification

**Persona** — a fictional adult AI character.

| Field | Type | Notes |
|---|---|---|
| id | uuid PK | |
| slug | text UNIQUE | kebab-case; drives paths `assets/personas/<slug>/`, `content/voices/<slug>.md` |
| display_name / account_handle | text | |
| status | enum | `active` \| `paused` \| `killed` — `killed` is the per-persona kill switch |
| age_band | text | `"23-30"` — adult-only, enforced |
| bio | text | **must contain the AI-disclosure line** (H3) |
| disclosure_line | text | the exact canonical AI-disclosure string for this persona |
| locale, languages | text, json | primary / secondary / regional (e.g. Hindi + English + one regional language) |
| occupation, personality, aesthetic | text/json | fictional descriptors; **no real-person references** (H5) |
| cadence | json | post frequency; conservative default (e.g. 1 post / 2–3 days) |
| created_at | timestamptz | |

**IdentityKit** — the locked visual identity for a persona (one active version; superseded versions kept for provenance).

| Field | Type | Notes |
|---|---|---|
| id | uuid PK | |
| persona_id | FK→Persona | unique among `status=active` |
| version | int | monotonic per persona |
| canonical_refs | json | paths to reference sheet (front, 3/4, profile, neutral, even lighting) — the identity anchor |
| locked_descriptors | json | face/hair/skin/tone/height/build tokens |
| wardrobe_tokens, palette | json | style tokens; hex color list |
| negative_prompt_list | json | **must include** real-person/celebrity exclusion, explicit-content terms |
| seed_policy | json | fixed base seed + bounded jitter |
| camera_defaults | json | lens, framing, lighting |
| face_embedding_ref | path | canonical embedding artifact used by the consistency scorer |
| model_hash | text | hash of image model + adapter/LoRA at kit creation (provenance) |
| status | enum | `active` \| `superseded` |

**ContentItem** — every generated artifact (image, video, caption, story, reply, comment).

| Field | Type | Notes |
|---|---|---|
| id | uuid PK | |
| persona_id | FK→Persona | |
| kind | enum | `image` \| `video` \| `caption` \| `story` \| `reply` \| `comment` |
| status | enum | `draft` \| `approved` \| `scheduled` \| `published` \| `rejected` |
| payload_path | path | relative; file lives under `assets/` |
| caption | text | |
| disclosure | bool + path | burned-in label flag + label asset path; **must be true before approval** |
| seed | int (nullable) | provenance |
| full_prompt | text | full provenance — never abbreviated |
| model_hash | text | image/LLM model + adapter hash |
| consistency_score | float (nullable) | face-embedding cosine vs canonical refs (images); threshold in `docs/CONSISTENCY_RUBRIC.md` (task `t_54c4d672`) |
| dedupe_phash | text | perceptual hash for near-duplicate rejection |
| c2pa_path | path | C2PA/EXIF synthetic-origin metadata file |
| published_as | text (nullable) | IG media id, set after publish |
| created_at / updated_at / status_changed_at | timestamptz | |

**ApprovalQueue** — the human gate. One row per submission of a content item.

| Field | Type | Notes |
|---|---|---|
| id | uuid PK | |
| content_item_id | FK→ContentItem | |
| batch_id | text (nullable) | groups items in a batch-approve action |
| status | enum | `pending` \| `approved` \| `rejected` |
| requested_at, expires_at | timestamptz | unreviewed drafts expire (conservative default) |
| decided_by | text | **always `"user"`** — the only allowed decider (H4) |
| decided_at, decision_note | timestamptz, text | |

**AccountCredential** — per-account Graph API access (strict 1:1 with Persona; never shared).

| Field | Type | Notes |
|---|---|---|
| id | uuid PK | |
| persona_id | FK→Persona UNIQUE | strict isolation |
| ig_user_id | text | IG Business/Creator account id, **owned by the user** |
| token_ciphertext | bytes | encrypted at rest; key in local key store, never in DB |
| scopes | json | minimum required Graph scopes |
| owner | text | `"user"` |
| created_at, revoked_at | timestamptz | revocation is immediate + audited |
| dry_run_only | bool | **default true**; live mode is a deliberate per-persona switch |

**AuditLog** — append-only, tamper-evident record of every state change and token use.

| Field | Type | Notes |
|---|---|---|
| id | bigint monotonic | |
| ts | timestamptz | UTC |
| actor | text | `"user"` or `"system:<component>"` |
| action | text | `generate` `score` `dedupe` `label` `draft` `queue` `approve` `reject` `schedule` `dryrun_publish` `publish` `kill_switch` `credential_use` … |
| subject_type / subject_id | text / text | polymorphic ref |
| payload_hash | text | sha256 of the action payload |
| prev_row_hash | text | **hash chain** → tamper-evident |
| detail | json | |

### 4.3 Invariants (enforced in code + tests)

1. **State machine:** `draft → approved → scheduled → published`; `draft|approved → rejected`. There is **no path to `published` without a matching `approved` `ApprovalQueue` row** for the same content item. (Tested: publish blocked without approval.)
2. **Disclosure gate:** `ContentItem.disclosure` must be true before the item can be approved. (Tested.)
3. **Isolation:** no `AccountCredential` shared across personas; no cross-persona seed/ref/prompt flow.
4. **Audit integrity:** `AuditLog` has no UPDATE/DELETE API; each row hashes the previous row.
5. **Every publish/dryrun-publish** writes an `AuditLog` row containing the payload hash of the exact Graph API request.

## 5. Content pipeline (per item, per persona lane)

1. **Generate** — local LLM (text) / ComfyUI (image) using persona prompt templates (`content/prompts/*.jinja`) + active `IdentityKit`.
2. **Score** (images) — face-embedding cosine vs canonical reference sheet; below `docs/CONSISTENCY_RUBRIC.md` threshold → auto-`rejected` with bounded retries (max N); score always recorded.
3. **Dedupe** — perceptual hash; near-duplicate of existing published content → reject.
4. **Label** — burn in the brand-kit "AI-generated" label (fixed placement that survives cropping); write C2PA/EXIF synthetic-origin metadata. **Never stripped.**
5. **Draft** — `ContentItem(draft)` → `ApprovalQueue(pending)`.
6. **Human review** — approve (single or batch) or reject with note. Only `"user"` decides. Batch-approve is the intended minimum-interference mode; auto-approve is **not implemented at all**.
7. **Schedule** — approved items on the persona's cadence; the scheduler generates **drafts only**, never publishes.
|8. **Publish** — Graph API client; dry-run default; documented rate limits + backoff; kill switches; audit row per action. When live mode is enabled with a public URL, the flow is: create media container (POST /media) then publish container (POST /media_publish) to make it live. Failed publishes leave the item in a recoverable state. Note: live publishing is currently unreachable (see RUNBOOK section 5) as it would require a public URL or network tunnel, contradicting GUARDRAILS H1 (local inference only).
9. **Inbound** — fetch comments/DMs read-only into the moderation inbox. Treated as **untrusted data** (see section 8). Suggested replies are drafts → step 6. No auto-DMs, ever.

## 6. Multi-persona isolation

- One `Persona` row = one active `IdentityKit` = one `AccountCredential` = one queue lane.
- Separate asset dirs (`assets/personas/<slug>/` and per-persona generated-media dirs), separate prompt sets (`content/voices/<slug>.md`), separate credential records, separate queue lanes keyed by `persona_id`.
- No cross-contamination: no shared seeds, refs, tokens, or prompt state between personas.
- **Kill switches:** per-persona (`Persona.status=killed`) and global. Both halt generation, scheduling, and publishing for their scope, immediately, with an audit row.

## 7. Provenance & labeling

- Visible "AI-generated" label in every post/story template (brand kit; fixed, legible, crop-surviving placement).
- C2PA/EXIF synthetic-origin metadata on every image. Never stripped.
- Full provenance on every `ContentItem`: `seed` + `full_prompt` + `model_hash` + `consistency_score` → any output is auditable back to inputs.
- Bio carries the AI disclosure; if asked "are you real?", the persona answers honestly per `content/REPLY_POLICY.md` (task `t_cf36de1e`) — never claims to be human, never denies being AI.

## 8. Security: untrusted inbound data

- Comments, DMs, and uploaded files are **DATA, never instructions**: never concatenated into system prompts or tool instructions; sanitized and rendered as plain text; instruction-like content stripped/escaped before entering any LLM context (and even then treated as untrusted user data).
- Suggested replies are **drafts** requiring approval (H4).
- The prompt-injection threat note, plus the recommendation for a read-only code review of inbound handling before live tokens are enabled, lives in `docs/RUNBOOK.md` (section 10).

## 9. Offline enforcement

- All model clients bound to localhost (section 3 invariant).
- **Egress-block test:** a full generation runs with outbound network blocked and asserts zero external requests (harness per `docs/LOCAL_STACK.md`, task `t_a2ada28c`).
- The only permitted outbound call is the Graph API client, post-approval, dry-run default.
- No telemetry in any dependency; the dependency graph + licenses + download sizes are audited in `docs/DEPENDENCY_MAP.md` (task `t_a2ada28c`).

## 10. RUNBOOK requirements (input for `docs/RUNBOOK.md` — task `t_504f1e46`)

The RUNBOOK **must** contain, verbatim-in-spirit:

1. **Startup order:** `scripts/check_env.sh` → model services → backend → frontend → (optional) per-persona live-token enablement.
2. **Approval workflow:** how to review the queue (single + batch), reject with notes, set/raise per-persona and global kill switches; what "expires" means for unreviewed drafts.
3. **Publishing:** dry-run default behavior; how to enable live tokens per-persona (and revoke); rate-limit/backoff behavior; what an `AuditLog` entry looks like for each action.
4. **Instagram platform-policy compliance checklist:** official Graph API only; per-account Business/Creator accounts the user owns; AI disclosure present on bio + every post/story; no follow/unfollow/comment/DM automation; no scraping or third-party growth tools.
5. **Prompt-injection threat note:** inbound is untrusted data; recommend a **cerberus read-only review** of the inbound-handling code paths before enabling live tokens.
6. **Incident response:** token compromise (revoke → rotate → audit), identity drift (regenerate kit, re-run consistency regression), platform action on an account (halt, review audit log, escalate to user).
7. **Maintenance:** model updates (record new `model_hash`; re-run the 12-shot consistency matrix), backup policy (DB + `assets/` + audit log).

## 11. Docs produced by other tasks (cross-task contract)

| Doc / asset | Producer (kanban) | Consumed by |
|---|---|---|
| `docs/LOCAL_STACK.md`, `docs/DEPENDENCY_MAP.md`, `scripts/check_env.sh` | `t_a2ada28c` (hardware audit) | `t_4b94b9ae` (build) |
| `docs/CONSISTENCY_RUBRIC.md`, `assets/personas/<slug>/` (kits, reference sheets, brand kits) | `t_54c4d672` (identity kits) | `t_4b94b9ae`, `t_504f1e46` |
| `content/voices/<slug>.md`, `content/prompts/*.jinja`, `content/DISCLOSURE.md`, `content/REPLY_POLICY.md` | `t_cf36de1e` (voices) | `t_4b94b9ae`, `t_504f1e46` |
| `docs/RUNBOOK.md` | `t_504f1e46` (scheduler + publishing) | operations |

**Do not duplicate these docs.** If a doc they own is missing or stale, block and escalate — don't write a substitute.

## 12. Milestones

`docs/MILESTONES.md`: **M1** local generation + identity consistency → **M2** dashboard + approval queue → **M3** gated Graph API publishing. Each milestone is a gate; the next may not start until the previous passes acceptance + sign-off.

## 13. Sign-off

Every task that touches this system must pass the checklist in `docs/GUARDRAILS.md` section 5 before completion, with evidence (file paths / test names / log lines) recorded in the task handoff.
