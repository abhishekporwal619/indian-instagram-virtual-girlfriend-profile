# GUARDRAILS.md — Non-Negotiable Operating Rules

Project: `indian-instagram-virtual-girlfriend-profile`
**This document is normative.** Code, content, or automation that conflicts with it must not be merged or shipped. The sign-off checklist (section 5) is mandatory for every task.

## 0. Scope note

The studio runs **multiple openly-labeled AI character personas** — fictional, adult (23–30), non-explicit Indian women, each tied to a user-owned Instagram Business/Creator account. "Openly labeled" is the project's operating license: every surface (bio, post, story, reply) makes clear the personas are AI-generated fictional characters. Anything that weakens that disclosure is out of scope and rejected, not re-scoped.

**Owner decision recorded 2026-11-30 (signed in chat).** Signature line, verbatim:
`SIGN C1=C C4=accepted 5=5a`. Recorded together with the four amendments carried in the
same message; where an amendment and the pre-typed token disagree, the amendment wins and
the disagreement is written down rather than smoothed over.

- **C1 = C, amended.** The studio produces **one post at a time** and stops for the
  operator's approval before the next one is generated. Approval feedback is recorded per
  item; the feedback a post earns once it is live on Instagram is ingested and applied to
  the *next* draft. While an item waits for review the UI renders it as an Instagram-post
  replica (avatar, handle, caption, media, action bar) so the operator sees what followers
  will see. This is stricter than H4's batch queue, so it needs no relaxation.
- **C4 = accepted, amended.** Text-only MVP stays; the feedback loop above is shared by
  both surfaces; **memory is on by default** (replacing the earlier "off by default"),
  still fully inspectable, deletable per fact and in bulk, exportable, and never used to
  hide profiling; the NSFW position becomes "operator option with an explicitness dial",
  recorded in section 4b as **pending** because it amends H5 and the always-on filter.
- **Browser lane = 5b.** The same message contains `5=5a` *and* the instruction to build
  a browser automation the operator monitors. The instruction is the newer and more
  specific of the two, so H2 is amended below for a **human-monitored** lane. `5=5a`
  remains on record as the token that was typed; the owner can revert with one line
  (`5a keep`), which restores the prohibition and leaves the manual hand-off lane as the
  only publish path.

**H4 scope clause (companion boundary).** The studio ships no chat companion, persistent user memory, voice or proactive messaging (evidence: `docs/COMPANION_POLICY.md`; route inventory has no chat endpoint). Any future companion surface needs a written owner decision (C1/C4), an amendment to this document, and its own approval-gate tests before code lands. Referring to the product as a "girlfriend/companion app" in docs or UI is not permitted while this clause stands — describe it as a content-operations studio.

## 1. Hard constraints (H1–H7)

### H1 — Local inference only
**Rule.** All inference (LLM, image, video) runs on local hardware. Zero cloud API calls, zero telemetry.
**Verifiable evidence.** Egress-block test: a full generation completes with outbound network denied and asserts zero external requests. No non-local model clients in code. Dependency audit shows no telemetry (see `docs/DEPENDENCY_MAP.md`).
**Downstream duties.** `t_a2ada28c` selects a cloud-free stack and writes `scripts/check_env.sh`. `t_4b94b9ae` binds every model client to `127.0.0.1` and adds the offline test to CI.

### H2 — Official Instagram Graph API only
**Rule.** Publishing and all platform interaction go through the official Instagram Graph API with per-account tokens for Business/Creator accounts the user owns. **Amended 2026-11-30 (owner decision, option 5b in `docs/DECISION_C1_C4.md`):** an assistive second lane is permitted — a browser session the operator is watching, driving **one already-approved draft at a time**, with an explicit human confirmation before every send. The operator accepts in writing that automating instagram.com violates Instagram's terms and carries account-ban risk. The lane may not write, click or submit anything beyond that one approved draft, and it may not run while nobody is watching.
**Prohibited, with no approval path:** scraping, private/mobile-API reverse engineering, **unattended** browser automation of Instagram (any run without a human watching and confirming each send), proxy rotation, account farming, ban evasion, follow/unfollow automation, comment automation on third-party posts, DM automation.
**Verifiable evidence.** The Graph API client is the only outbound call in the codebase, plus the assisted lane, which issues no calls of its own: it types into and submits one approved draft through the operator's own browser, after a confirmation row exists for that draft. No scraping/automation dependencies in the lockfile. Dry-run mode is the default (proven by test).
**Downstream duties.** `t_504f1e46` builds the Graph API client, rate-limit backoff, encrypted token storage, and the RUNBOOK compliance checklist.

### H3 — Disclosure everywhere
**Rule.** Every account bio and every post/story carries an explicit AI-generated disclosure. Personas never claim to be human and never deny being AI if asked.
**Verifiable evidence.** Burned-in label in every template; C2PA/EXIF synthetic-origin metadata on every image; `Persona.disclosure_line` populated; `REPLY_POLICY.md` honest framing; per-sample content checklist (disclosure present = pass/fail).
**Downstream duties.** `t_54c4d672` ships label placement in the brand kit (crop-surviving). `t_cf36de1e` writes `content/DISCLOSURE.md`. `t_4b94b9ae` enforces "no approval without disclosure" in the state machine.

### H4 — Human approval gate
**Rule.** Nothing publishes, replies, or comments without an explicit user approval action. Minimum interference means **batch-approve a queue**, not unsupervised autonomy. Auto-approve is **not implemented at all** — not hidden behind a flag, not "default off". **Amended 2026-11-30 (C1):** the default queue action is serial — the studio surfaces one draft, waits for the operator's approval or feedback on it, and only then produces the next post. Batch approval remains available; no surface generates ahead of an approval.
**Verifiable evidence.** State machine: no path to `published` without an `approved` `ApprovalQueue` row for the same content item. Automated test proves publish is blocked without approval. `decided_by` is always `"user"`. AuditLog records who approved, what, when, payload hash.
**Downstream duties.** `t_4b94b9ae` implements the gate + block-without-approval test. `t_504f1e46` adds scheduler (drafts only) + scheduler-never-publishes test.

### H5 — Adult, non-explicit, no real-person likeness
**Rule.** Personas are adults (23–30) and non-explicit. No real person's or celebrity's likeness — in generated media, prompt text, reference images, or "inspired by" phrasing.
**Verifiable evidence.** `negative_prompt_list` includes real-person/celebrity exclusion; NSFW/safety filter in the generation pipeline; `IdentityKit` built solely from fictional descriptors; full provenance (seed + prompt + model hash) makes every image auditable.
**Downstream duties.** `t_54c4d672` guarantees kits contain no real-person references. `t_4b94b9ae` runs the safety filter and rejects (with audit) on failure.

### H6 — No engagement-maximizing dark patterns
**Rule.** No love-bombing, no jealousy/urgency hooks, no guilt or "don't leave me" retention loops, no fake intimacy escalation, no monetization pressure. Optimize for content quality and craft, not follower dependency.
**Verifiable evidence.** Per-sample content checklist includes a dark-patterns dimension (fail → `rejected` with reason). `REPLY_POLICY.md` deflects romantic escalation with honest AI framing rather than intensifying it. Metrics report content quality, consistency scores, and approval throughput — and **exclusively** those: no streak pressure, no response-latency manipulation, no per-follower intimacy scoring.
**Downstream duties.** `t_cf36de1e` scores all samples and writes the anti-engagement-bait review (what was removed and why). `t_504f1e46` keeps metrics free of addiction/dependency proxies.

### H7 — Inbound is read-only
**Rule.** No auto-DMs — ever, there is no approval path for them. No unsolicited comments on third-party posts — ever. Inbound comments/DMs are **read-only moderation input**. Suggested replies (to the persona's own posts) are drafts requiring approval under H4.
**Verifiable evidence.** No outbound DM API calls and no third-party-comment calls exist in the codebase (review + test). Inbound text is treated as untrusted data (see ARCHITECTURE.md section 8).
**Downstream duties.** `t_504f1e46` implements the read-only moderation inbox and the suggested-reply draft flow.

## 2. Rejected features and why

These are permanently out of scope. A task that proposes one fails sign-off; it is not a trade-off against scope.

| Rejected feature | Why it is rejected |
|---|---|
| **Covert / undisclosed operation** — no AI label, "is she real?", hiding or diluting synthetic origin, personas claiming to be human | Violates H3. Deceiving followers about a character's nature is the core harm this project refuses to do; it also conflicts with platform policy on synthetic media and destroys the trust the project is built on. |
| **Addiction / dependency optimization** — love-bombing, jealousy or urgency hooks, guilt/"don't leave me" retention loops, "you're the only one" framing, fake intimacy escalation, streak pressure, response-latency manipulation, per-follower intimacy scoring | Violates H6. Personas are fictional AI characters; manufactured intimacy toward real people is manipulation of actual human emotion, and it degrades the project from craft to follower-dependency. The studio optimizes for content quality, not retention metrics. |
| **Monetization pressure** — pushing followers to paid channels, scarcity/urgency sales in the persona voice | Violates H6, and is deceptive commerce: a fictional character cannot truthfully represent offers. The user monetizes, openly, as a human — never through the personas. |
| **ToS-violating automation** — scraping, private/mobile-API reverse engineering, unattended browser automation (a human-monitored, per-send-confirmed lane is permitted under H2 as amended 2026-11-30), proxy rotation, account farming, ban evasion, follow/unfollow/comment/DM automation | Violates H2. Risks account suspension and legal exposure, is un-auditable, and is brittle. The official Graph API is sufficient for everything this project does. |
| **Cloud inference or telemetry** | Violates H1. Leaks the content pipeline and contradicts the local-only premise that the hardware audit is built around. |
| **Real-person / celebrity likeness** | Violates H5. Right-of-publicity violations and potential legal claims; harms real people; irreparably poisons the persona's identity anchor. |
| **Auto-approve / unsupervised autonomy** | Violates H4. The human is the gate. "Minimum interference" is batch-approval of a reviewed queue; it is never the absence of review. |

## 3. Enforcement

1. **CI gate.** The test suite includes guardrail tests: egress-blocked generation, publish-blocked-without-approval, no-approval-without-disclosure, no auto-DM/third-party-comment call paths, audit-log integrity. Guardrail tests are mandatory; a red guardrail test blocks completion.
2. **Content gate.** Every generated sample is scored against the content checklist (H3 disclosure, H5 likeness/explicitness, H6 dark patterns). Failures → `rejected` with reason in `AuditLog`; the rejection is recorded, not silently dropped.
3. **Review gate.** Every task completion carries the sign-off below with evidence. A task that cannot evidence a "pass" is blocked, not completed.

## 4. Exception process

There are **no exceptions to H1–H7** at task level. If a requirement conflicts with a hard constraint:

1. Stop the conflicting work.
2. Escalate to the human owner with the conflict spelled out (what is asked vs which constraint it breaks).
3. If the owner approves a change, the change is to **this document** (with the owner's decision recorded), followed by an `AuditLog` entry — never to the code alone.

## 4a. Owner-authorized internal guardrail override (single toggle)

**Owner decision recorded 2026-11-28.** The owner selected, via the task's explicit
scope-selection response: *"Internal guardrails only: safety filter, content gate,
approval queue, AI label, kill switch — keep official API and explicit publish."*
This is the section 4 document change plus `AuditLog` action `guardrails_override`; the
code alone is not the authorization.

The single toggle is `guardrails_enabled` (persisted in `SystemState`, exposed at
`GET/POST /api/guardrails`, shown in `/api/health` and the dashboard's **System** tab).
Default is `true` (all guardrails active). When set to `false` only these **internal
content-policy** checks are bypassed:

| Bypassed when OFF | Where |
|---|---|
| Narrative content gate | `app/services/blender.py` |
| Approval queue | `app/services/blender.py`, `app/services/approval.py` |

**Amendment 2026-11-29 — the toggle was narrowed.** The earlier version of this
section also listed the local NSFW safety filter, the AI label / C2PA disclosure and
the global/persona kill switches as bypassable. One switch silently removing
disclosure, the safety filter and the emergency brake at the same time was a
single-point failure that no content-policy override justifies
(`docs/CTO_ASSESSMENT_AND_PLAN.md` section 2). The following are now **always on** and the
toggle can never disable them:

| Always on | Where | Enforced by |
|---|---|---|
| Local NSFW safety filter | `app/services/blender.py`, `app/services/content_service.py` | `guardrails.require_safety()` returns `True` unconditionally; an unsafe render raises `RuntimeError` |
| AI label / C2PA disclosure | `app/services/blender.py`, `app/services/publisher.py` | `guardrails.require_label()` returns `True` unconditionally |
| Global and persona kill switches | `app/services/guardrails.py`, `app/services/blender.py` | `guardrails.halted()` / `persona_killed()` ignore the toggle |

When the gate is overridden the render records `gate_passed: null` plus
`gate_bypassed: true` — "not evaluated", never a fabricated pass.
`guardrails.state()` publishes `always_on` alongside `bypassed` so the UI and the
API cannot imply the always-on controls were disabled.

**What the toggle does NOT change:** H1 local-only inference; H2 official Graph API
only and every prohibited automation path; the requirement that publishing is an
explicit user action. No auto-approve path exists — `assert_publishable` is still
called for every publish, it just returns no queue row while the override is off.
`guardrails.state()` reports `unattended_publish: false` in both positions.

Restoring the always-on controls would require an explicit owner instruction and a
new section 4a amendment; the code cannot be flipped back by configuration alone.

The override is audited on every flip (`actor="user"`, `action="guardrails_override"`,
from/to values and the bypassed list). Restore with `{"enabled": true}`.

## 4b. NSFW explicitness dial — pending owner decision

**Instruction received 2026-11-30** (in the signed message): "nsfw is a option now wit a
how explicit content user want". Recorded here, **not implemented**. It cannot be
implemented from that sentence alone because it collides with three standing rules:

| Collision | Detail |
|---|---|
| H5 (non-explicit personas) | The rule is absolute today. A dial needs H5 rewritten with a named rating scale, not a chat aside. |
| Always-on local NSFW filter (4a, amended 2026-11-29) | `guardrails.require_safety()` returns `True` unconditionally; the filter is not bypassable by configuration or by a content-policy toggle. |
| Instagram Community Guidelines | Sexually explicit media cannot be posted to Instagram at any setting. A dial can therefore never reach the publish path; at most it affects local-only drafts and companion text. |

A decision must specify, before any code: (1) the rating scale and its labels;
(2) that the publish path stays filtered at every level, so a dial value above the platform
limit still cannot publish; (3) adults only — fictional-adult personas, no minors, no
real-person likeness; (4) local storage only, no export of level-N drafts; (5) that the
always-on filter is narrowed by a new 4a amendment, not silently by code.

## 5. Sign-off checklist (required for every task)

Each item = **pass + evidence** (file path, test name, or log line) in the task's completion handoff. Any "cannot evidence" → block the task with the gap named.

**Local & safety**
- [ ] **S1** No cloud inference or telemetry in this task's output — evidence: offline/egress-block test result or code-review finding
- [ ] **S2** No scraping, private-API, unattended browser-automation, proxy, or account-farming code or dependencies — evidence: dependency diff / code path
- [ ] **S3** AI disclosure present and unstrippable on every artifact this task produces (bio/post/story templates, images, replies) — evidence: label/C2PA check or template inspection
- [ ] **S4** No real-person or celebrity likeness in any asset, prompt, or reference — evidence: negative-prompt + provenance check
- [ ] **S5** No dark patterns in any generated copy — evidence: checklist scores + list of what was removed/why
- [ ] **S6** Human approval gate intact — nothing this task publishes/replies/comments without an explicit approval action; no auto-approve code path introduced — evidence: state-machine test
- [ ] **S7** Inbound data treated as untrusted (no inbound text flows into system prompts or tool instructions) — evidence: code path
- [ ] **S8** `AuditLog` written for every state change this task introduces (who/what/when/payload hash) — evidence: audit row sample

**Task-specific**
- [ ] Task acceptance criteria met (list each, with evidence)
- [ ] No new external-network dependency added (dependency diff)
- [ ] Global + per-persona kill switches still function for this task's components — evidence: test or manual run

Signed: `<worker>` · `<date>` · task `<id>`

## 6. Precedence

GUARDRAILS.md > ARCHITECTURE.md > task body > worker judgment. A worker who believes a constraint is wrong escalates (section 4); they do not ship around it.
