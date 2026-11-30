# CPO Product Plan — "Virtual Girlfriend" (Ananya / Meera / Zoya)

Author: CPO pass, 2026-11-30. Every number below was read from the live database and the
running API on this machine at the time of writing, not from earlier documents. Where the
documents and the system disagree, the system wins.

Precedence unchanged: `docs/GUARDRAILS.md` > `docs/ARCHITECTURE.md` > this file.

---

## 1. What the product actually is today

Verified state (`data/studio.db`, `:8000/api/health`, `:8000/api/metrics`):

| Fact | Value |
|---|---|
| Personas | 3 — Ananya Iyer (@ananya.cooks, 29), Meera Sharma (@meera, 26), Zoya Khan (@zoya, 28) |
| Content items | 100 — 17 approved (12 caption, 5 image), 83 rejected |
| **Published** | **0** (`content_published: 0`, `published_as` null on every row) |
| Distinct approved images | **3 files**, one of them approved three times under three row ids |
| Approved images with a consistency score | **1 of 5** |
| Real consistency samples | 73 — mean **0.754**, min **0.659** (threshold 0.62) |
| Audit chain | 515 rows, hash-chained, verified |
| Runtime | `dry_run: true`, mocked Graph API, no public host, loopback only |
| Guardrails | `ai_label`, `safety_filter`, `kill_switch` non-overridable; `no_auto_approve`, `explicit_publish_required` on |
| Scheduler | armed, assisted mode, has fired and produced drafts |
| Chat / companion surface | **does not exist** (`docs/COMPANION_POLICY.md`: not implemented) |
| Tests | 237 backend, 10 frontend, CI green |

In one sentence: **a well-engineered synthetic-media factory that has never shipped a single
post and has no customer.** It can make a photorealistic Indian woman cook, pose and speak on
this machine, it has a working manual hand-off lane that nobody has ever used, and nothing in
the product is a "girlfriend" in the sense the name promises.

That is not a bug list — it is a positioning problem, and it is the whole of this plan.

---

## 2. The three gaps that matter (ranked)

### Gap 1 — An exit door exists and has never been used. Nothing is published.
**Correction to the first draft of this section (2026-11-30, verified against the running
API):** it is not true that nothing *can* be published. The manual hand-off lane ships and
works — `backend/app/services/handoff.py`, the Publish tab, `GET /api/publish/ready`,
`GET /api/publish/packet/{id}`, `POST /api/publish/manual`. A live call to
`/api/publish/ready` returns an approved Zoya image (`d2c3cff2…`) with `ready: true` and no
blocking reasons. So a real, labelled, human-posted item is **one packet and one paste away
today**, with no new code and no TOS exposure.

The gap is demand, not capability. Three things keep the door shut in practice:

1. **Nobody has walked through it.** `status='published'` count is 0. The lane needs a human
   to download the media, post it in their own browser and paste the permalink back —
   a four-step manual loop the operator has not run even once.
2. **The pairing graph points at the wrong things.** Every approved caption is paired into an
   image that was later *rejected*, so `/api/publish/ready` correctly marks all of them
   `ready: false` with "approve that image to post it". The one genuinely postable item is an
   image with an empty `caption_preview`. In practice the queue offers a photo with no words
   or words with no photo.
3. **The Graph API lane is structurally unusable from this machine** — `dry_run: true` by
   configuration, and Instagram fetches `image_url` server-side, so a `127.0.0.1` asset URL can
   never be retrieved by Meta. Physics of the API, not a missing feature. This makes the manual
   lane the only real publishing path, which raises its priority rather than lowering it.

Consequence: 81 items were rejected in 20 seconds on 2026-11-30 13:18:37–13:18:57, and the
17 approved rows have nowhere to go that anyone has actually used. The approval queue is
functioning as a pressure vessel whose valve is open but unattended. That is also why the
rejection count looks pathological: with the only *habitual* action being "approve or reject",
and no post ever leaving, the queue degenerates into a generator of rejects.

**So Phase A is not "build an exit door". It is: walk one post through the door that already
exists, then close the three defects that make the walk awkward.**

### Gap 2 — There is no customer surface, so "virtual girlfriend" is a name, not a product.
The app is content operations: generate → gate → approve → export. A girlfriend product is
conversation: memory, presence, reply, continuity. `docs/COMPANION_POLICY.md` correctly
requires a written owner decision (C1/C4) plus a `GUARDRAILS sections 0 and 1` amendment plus tests plus
a live probe before a single chat route exists. **That decision has never been written.**
Until it is, every week of work here is spent on the wrong half of the name.

### Gap 3 — The quality bar is asserted, not measured — and the approved inventory is thinner
than the dashboard suggests.
5 approved image rows resolve to 3 distinct files (one image is approved three times under
three ids — the dedupe check exists in `contentitem.dedupe_phash` but clearly does not gate
approval). Only 1 of 5 approved images carries a consistency score at all. `identitykit.model_hash`
is empty for all three personas, so the "12/12 certified" identity claim still cannot be
backed by a hash. A stakeholder opening this dashboard would reasonably believe there are five
publishable photographs; there are three, and only one was ever scored against the persona.

---

## 3. Positioning — the decision that gates everything

| Option | What ships | Time to something real | Honest verdict |
|---|---|---|---|
| **A. Content studio** | 3 personas posting a few times a week to owned accounts, human-approved, labelled | 1–2 weeks | The only thing that can ship this month. Audience-building asset. |
| **B. Companion** | local text chat with Ananya, opt-in memory, disclosure on every turn | 6–10 weeks | The only thing that matches the name. Needs C1/C4 in writing and a guardrails amendment. |
| **C. Studio under companion** | A as the public face, B as the product | A first, then B | Previously recommended by the CTO pass; still correct, but only if B is actually funded with a decision. |

**My recommendation as CPO: C, but with the order made explicit and the stall broken.** Do
A as a 2-week sprint because it is the only way to learn whether anyone wants this at all,
and hold B's decision checkpoint at the *end* of that sprint rather than open-endedly, so
"virtual girlfriend" stops being undefined. If C1/C4 is not signed by then, rename the product
to what it is (a persona content studio) and stop claiming the other half.

Nothing about A requires a chat surface, voice, or memory. Nothing about A is blocked by
missing capability — the manual lane exists. A is blocked only by the fact that no post has
yet been walked through it, and by the three defects in section A2 that make the walk awkward.

---

## 4. North Star and guardrail metrics

North Star: **published pieces per week that carry verified evidence** (screenshot URL for
assisted, Graph media id for API) — currently 0, target 3–5.

Supporting, all already measurable from `auditlog`/`contentitem`:

- distinct publishable assets (not rows — files) — currently 3
- approval rate = approved / (approved + rejected), target > 40% (currently 17%)
- approval→publish cycle time, target < 48 h
- % published pieces carrying the AI label + C2PA sidecar — must be 100%, non-negotiable
- consistency mean/min with `n` — 0.754 / 0.659, n=73
- reject-reason coverage — **currently 0%**, see section 6

Explicitly excluded (H6): streaks, DAU, "intimacy", engagement maximisation, retention curves.

---

## 5. Roadmap

### Phase A — Open the exit door (1–2 weeks, no new product surface)

Exit criteria: one real, labelled, human-confirmed post live on one owned account, with
evidence on disk and an audit row that says a human sent it.

A1. **Resolve the guardrail contradiction first.** Either the code's `no_platform_automation`
    matches the owner's `.hermes.md` browser-lane decision, or the decision is withdrawn. Two
    documents cannot both be authoritative. This needs a `GUARDRAILS` amendment explicitly
    scoping the assisted lane (compose/submit one approved draft, per-item nonce, screenshot
    evidence, never unattended) — plus a test that proves an unconfirmed attempt is refused.
A2. **Build the assisted lane** exactly as `PLAN_NEXT_STEPS.md` Phase 1 specifies:
    `services/browser_publish.py` (`FocusGuard`, `InputDriver`, staging macro,
    `confirm_and_share(nonce)`), `api/browser.py`, `data/browser_calibration.json`,
    `data/browser_evidence/`, `STUDIO_BROWSER_ENABLED` default off, `STUDIO_PIN` required,
    expiring nonce, screenshot captured after submit and stored as evidence.
A3. **Dedupe at approval.** One file = one approval. Reject duplicate `payload_path` at the
    approve endpoint and surface it in the queue ("this asset is already approved").
A4. **Batch-op safety.** The 13:18 event moved 81 items through the queue in 20 seconds with
    no confirmation and no reason recorded. Require an explicit confirm for any batch > 10 and
    a free-text/structured reason. `auditlog.detail` for reject currently contains only
    `{"batch_id": null, "disclosure": true}` — add `reason`, `batch_id`, `count`, `source`.
A5. **Decide the publishing cadence** (3/week/persona?) and the account set (which of
    @ananya.cooks / @meera / @zoya is real and logged in). One account first.

### Phase B — A rhythm worth judging (2–3 weeks)

B1. Quality gate that a human can trust: score every approved image, backfill the 4 unscored
    ones, and populate `identitykit.model_hash` so the certification claim is real.
B2. Content structure: the storyboards and scene bibles already in `docs/` become a 12-piece
    per-persona arc, so posting is not "pick whatever is in the queue".
B3. Reel path end-to-end: existing `/api/voice/mux` draft → approval → assisted publish.
    Note `feature_video=false`: no generated video, so reels are stills+voice over stills.
B4. Observed defect to fix on the way: one scheduler job died with
    `sqlite3.OperationalError: database is locked` (job `03410946`), i.e. the armed scheduler
    and API contend for SQLite. Under a real posting cadence this becomes data loss.

### Phase C — The companion (only after a written C1/C4 decision; 6–10 weeks)

Scope if signed: text chat with one persona, local inference only, opt-in per-conversation
memory that is inspectable/exportable/deletable, disclosure on every turn, no voice, no
proactive messages, no monetised attachment mechanics. What it reuses from today: persona IP,
`guardrails.py`, the safety classifier, the audit chain. What it does not reuse: the
Instagram machinery — it is a different product sharing a repository.

### Phase D — Harden (as needed)

Local PIN before any non-owner use (the same port can approve and publish), signed installer,
second-machine restore test, `data/.token_key` backup story.

---

## 6. Risks that would sink this

| Risk | Why it is real here | Mitigation |
|---|---|---|
| Account suspension via browser lane | Automating instagram.com violates their terms, by the owner's own acknowledged acceptance (2026-11-30) | Personal account only, per-item confirm, human-paced, low volume, stop on any challenge; Graph API remains preferred where reachable |
| Undisclosed synthetic media | The product's entire perception of value comes from "looks real"; `photo_realism.py` asks for exactly that | Label non-overridable (already true), C2PA sidecar on every export, no compression that strips it |
| Zero audience feedback loop | 0 published means 0 market signal after weeks of work | Phase A exists solely to get one post out |
| Single GPU contention | Chat + SDXL on one 12 GB 4070 SUPER cannot run together | Queue images; never concurrent in MVP (already the plan) |
| Approval queue as a rejection generator | 83% reject rate with reasons unrecorded | section 5 A4 |
| Unbounded scope creep into "companion" without the decision | Name implies it, code forbids it | This document's section 3 checkpoint |

---

## 7. Decisions I need from Abhishek

1. **C1/C4 — product shape.** Studio only, companion only, or studio-then-companion (my
   recommendation) — and if companion, sign the `COMPANION_POLICY.md` scope in writing.
2. **Exit door.** Confirm the assisted browser lane is the sanctioned path (it already is in
   `.hermes.md`); I will then amend `GUARDRAILS` to match and build it. Which account goes
   first?
3. **Cadence + quality bar.** Posts per week per persona, and the minimum realism score you
   would personally post.
4. **C5 — local PIN** before this runs on any machine but yours.

---

## 8. First five actions (this week)

1. Amend `GUARDRAILS` for the assisted lane; add the refusal test. (section 5 A1)
2. Commit the tree — it is clean at `2ca314d`; keep it that way as the lane is built.
3. Build `browser_publish.py` + `api/browser.py` behind `STUDIO_BROWSER_ENABLED=false` and
   `STUDIO_PIN`. (section 5 A2)
4. Ship dedupe-at-approval and the batch-reason/confirm guard. (section 5 A3/A4)
5. Publish exactly one labelled post to one owned account, capture the evidence file, and
   read it back in the dashboard. That single event converts this project from a well-built
   machine into a product.