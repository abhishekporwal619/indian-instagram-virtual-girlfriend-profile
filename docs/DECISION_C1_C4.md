# DECISION_C1_C4.md — owner sign-off sheet

Status: **SIGNED 2026-11-30** (owner: Abhishek Porwal), with four amendments carried in the
same message. Signature line, verbatim: `SIGN C1=C C4=accepted 5=5a`.

Where an amendment in section 0 and the pre-typed token disagree, the amendment wins and
the disagreement is recorded here rather than smoothed over. Section 5 resolves the one
disagreement that matters: the token says 5a, the instruction says build the monitored
browser lane, so the recorded decision is **5b** and 5a stays on record as typed.

Authority order: `docs/GUARDRAILS.md` > `docs/ARCHITECTURE.md` > this file. This file
records owner decisions; it cannot weaken H1–H7 on its own. Every amendment below is
mirrored in `docs/GUARDRAILS.md` (section 0 history note, H2, H4, section 2, section 4b).

---

## 0. What was signed, and the four amendments

**Signed:** C1 = C (studio first, companion on the same backend after 20 published posts);
C4 = text chat + memory + safety gates, no voice, no proactive messages.

**Amendment 1 — C1 is serial, not batch.** The studio produces **one post at a time** and
stops for approval before generating the next. Stricter than H4's batch queue, so it
relaxes nothing; the batch queue stays available but is no longer the default path.

**Amendment 2 — closed feedback loop.** The studio reads the feedback a published
Instagram post actually earns (insights, comments) and applies it to the next draft.
This is the first feature that needs `instagram_manage_insights` on top of the current
publish scope, and it is the only thing that makes the publish loop closed rather than
open. Feedback is summarised into explicit, auditable signals (what worked, what did not,
one line of intent for the next post), stored on the post row, and shown on the next
draft's review screen so the operator can see the causal link. No feedback signal may
publish, schedule or auto-approve anything.

**Amendment 3 — the review screen is an Instagram replica.** While an item waits for
approval, the UI renders it as it will appear on Instagram: circular avatar, handle, media,
caption, like/comment/share bar, disclosure label in place. The operator approves the thing
followers will see, not a form. Presentation only — no data model, no gate changes.

**Amendment 4 — C4 scope changes.** The companion reuses the same feedback signal;
**memory is on by default** (replacing "opt-in, off by default"), still fully inspectable,
deletable per fact and in bulk, and exportable; the NSFW position becomes "operator option
with an explicitness dial", which is **pending** — see `GUARDRAILS.md` section 4b and
section 6 below.

---

## 1. C1 — Product direction

> **C1 = C.** The studio is the content layer and stays the only thing that runs until it
> has published at least 20 approved posts on a real account. The companion is the
> product direction, built on the same persona/approval/audit backend, and does not start
> before that publish threshold is met.

Why C and not B: the studio has 0 published posts. A companion on top of that is a chat
window attached to a brand nobody has seen. Why not A (studio only): the owner has said
the companion is the point, and pretending otherwise would make this plan dishonest.

**Unlocks:** Phase C planning documents (chat surface design, memory specification, safety
test plan) may be written now. It does not unlock chat code — that needs the amendments in
section 4 below.

**Reversible:** yes, until Phase 2 chat code lands. Written reversal = edit this line and
commit; the studio keeps working unchanged either way.

---

## 2. C4 — Companion scope for the MVP

> **C4 = text-only chat, inspectable memory (on by default per amendment 4), and safety
> gates — nothing else.**
>
> In scope:
> - A text chat surface per persona, local inference only (H1), each turn disclosing the
>   persona is an AI character (H3).
> - **Memory on by default**, fully visible: the operator can see every stored fact,
>   delete one, delete all, and export them as a file. No hidden profiling. Turning it off
>   is a single toggle that also purges, and the UI shows what was stored and why.
> - Feedback from published posts (amendment 2) available to the companion as the same
>   auditable signals, never as an opaque embedding.
> - Safety gates before a reply is shown: NSFW filter, disclosure check, and a
>   no-romantic-escalation check (H5, H6).
> - A hard session-not-goal design: no daily streaks, no "come back" prompts, no intimacy
>   score, no jealousy or guilt lines (H6).
>
> Out of scope under this signature (each needs its own later decision):
> - Voice in the chat surface. (Voice rendering for content already exists and is
>   unaffected — this only excludes it from a companion conversation.)
> - Proactive or unsolicited messages of any kind.
> - Cloud inference, any external API for chat.
> - Any "companion mode" flag that bypasses approval, disclosure or the kill switch.

**Unlocks when the section 4 amendments land:** implementation of the text chat surface,
one feature at a time, each with tests proving no path messages or publishes without a
human approval row.

**Reversible:** yes. The kill switch and the feature flag both turn it off; memory is
deletable by design, so reversal leaves no residue.

---

## 3. What signing does **not** authorise

- Publishing anything without a human approval row (H4), or any unattended/auto-approve mode.
- Any weakening of the AI label, safety filter, C2PA metadata or kill switches (C2).
- Live Graph API publishing, which stays `STUDIO_DRY_RUN=true` until C3 is decided.
- Any browser automation beyond the narrow lane in section 5, and never unattended.
- Any Hermes/Windows cron or scheduled task (C8 — each one needs its own explicit yes).
- Creating, enabling or editing any scheduled job.

---

## 4. Required amendments before any companion code lands

1. `GUARDRAILS.md` section 0 — replace the "H4 scope clause (companion boundary)"
   paragraph with a clause stating the companion is in scope under C4's limits, keeping
   the "no chat without an approval row for outbound content" rule and the ban on
   proactive messaging. Partly done: the signed decision is recorded above the clause; the
   clause itself flips when the first chat commit lands.
2. `GUARDRAILS.md` H6 — add explicit evidence requirements for the chat surface: no streak,
   no intimacy score, no escalation-intensifying reply, plus a test for each.
3. `COMPANION_POLICY.md` — flip status from "not implemented" to "in scope under
   DECISION_C1_C4.md", carrying over the six bullets in section 2 verbatim as the boundary.
4. Tests that must exist and pass before the surface is reachable from the UI:
   - a reply cannot be generated without passing the safety gates;
   - memory is empty after delete-all, and every stored fact is attributable to a turn;
   - no code path sends a message outward without an approval row.

---

## 5. Browser lane — resolved to 5b

The message carried both `5=5a` and "build browser controlled automation that relies on
user monitoring it". Those are opposite instructions. Recorded decision: **5b**, because
the build instruction is the newer and more specific one, with the 5a token preserved
above.

What 5b permits, narrowly: a browser session the operator is watching; one already-approved
draft at a time; an explicit human confirmation immediately before the send; nothing
written, clicked or submitted beyond that draft; the lane stops if the operator stops.

What it does not permit: any unattended run, any scraping, any second action after the
send, any automation of comments, DMs, follows or third-party pages.

**Revert to 5a** with the single line `5a keep` in chat. That restores the absolute
prohibition in H2 and leaves the manual hand-off lane (`backend/app/services/handoff.py`,
Publish tab, build packet, post by hand, paste permalink) as the only publish path.

---

## 6. Pending — NSFW explicitness dial

Instruction received, **not implemented**: "nsfw is a option now wit a how explicit
content user want". It amends H5 and the always-on safety filter, and it runs into
Instagram's own Community Guidelines, so it is parked in `GUARDRAILS.md` section 4b until
the owner answers three questions:

1. What is the scale (how many levels, what does each level permit)?
2. Confirm the publish path stays clean at every level — explicit media cannot go to
   Instagram regardless of the dial.
3. Confirm adults only: fictional-adult personas, no minors, no real-person likeness.

On a yes, the order is: H5 rewrite, section 4a amendment narrowing the always-on filter,
`Persona.explicitness_level` defaulting to today's strictest value, then the dial in the
UI — with the publish path still refusing above the platform limit.

---

## 7. Signature

```
C1 (product direction)            = C                      [x] accepted 2026-11-30
C4 (companion MVP scope)          = text + memory + gates  [x] accepted 2026-11-30
                                  (+ amendments 2 and 4)
5  (browser lane)                 = 5b (token was 5a)      [x] recorded 2026-11-30
NSFW dial                         = pending (section 6)    [ ] not decided

Owner:      Abhishek Porwal
Date:       2026-11-30 20:35 IST
Signature:  SIGN C1=C C4=accepted 5=5a  (+ four amendments, 5 resolved to 5b)
```

Once signed, the assistant records the line in `docs/GUARDRAILS.md` section 0's history
note, commits both files, and Phase C work may begin — one item at a time, tests first.
