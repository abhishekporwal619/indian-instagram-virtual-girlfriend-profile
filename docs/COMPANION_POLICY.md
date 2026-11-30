# COMPANION_POLICY.md — companion/chat scope boundary

Status (2026-11-29): **not implemented.** This document is a boundary policy, not a
feature announcement. The running product is a content-operations studio: generate,
review, approve, and (in dry-run) log a Graph API publish payload. There is no chat
route, no conversational UI, no persistent user memory, no voice and no proactive
messaging. Verified by route inventory: the only reply-related endpoint is
`POST /api/inbox/suggest-reply`, which creates a *draft* for the approval queue;
H4 still requires a human decision before anything is sent.

## Scope if the owner ever approves a companion (decision C1/C4)

- Adult, fictional, openly AI-labelled character only. Disclosure travels with
  every turn; "is she real?" is answered honestly, never evaded (H3).
- Local inference only (H1). No cloud model calls, no telemetry.
- No romantic escalation, jealousy, guilt, streak pressure or intimacy scoring
  (H6). Affectionate *tone* in scheduled caption drafts is not a relationship claim.
- No private persistent memory of the operator by default. Any memory feature must
  be opt-in, inspectable and deletable; the operator can export and erase it.
- No unsolicited outbound messages, follow/unfollow, third-party comments or DMs
  (H2, H7). Suggested replies stay drafts under H4.
- No "companion mode" flag that quietly bypasses approval, disclosure or kill switches.

## Change control

Adding a companion surface requires, in order: a written owner decision on C1/C4,
an amendment to `GUARDRAILS.md` section 0/section 1 reviewed against H1–H7, tests proving that
no path publishes or messages without approval, and a live probe of the new
surface. Until then, requests for chat/memory/voice are logged as **out of scope**
and not built.

A broad instruction such as “do everything” is **not** a written C1/C4 decision: the companion surface remains out of scope and unbuilt as of 2026-11-29.

This boundary does not block the current studio work: identity matrices, content
generation and the approval queue remain the product.
