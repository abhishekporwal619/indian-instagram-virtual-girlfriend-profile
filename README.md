# indian-instagram-virtual-girlfriend-profile

Fully-local studio for **multiple openly-labeled AI character personas** (fictional, adult, non-explicit Indian women), each with a consistent face/voice, its own draft pipeline, and its own user-owned Instagram Business/Creator account. Publishing is approval-gated and goes **only** through the official Instagram Graph API.

## Read order

1. `docs/GUARDRAILS.md` — **normative.** Hard constraints H1–H7, rejected features, sign-off checklist (mandatory for every task).
2. `docs/ARCHITECTURE.md` — topology, data model + ERD, content pipeline, isolation, provenance, security, RUNBOOK requirements.
3. `docs/MILESTONES.md` — M1 → M2 → M3 gates, acceptance criteria, kanban task mapping.

## Layout

```
indian-instagram-virtual-girlfriend-profile/
├── docs/          # specs (this set) + LOCAL_STACK, DEPENDENCY_MAP, CONSISTENCY_RUBRIC, RUNBOOK (other tasks)
├── assets/
│   └── personas/  # per-persona identity kits, reference sheets, brand kits (t_54c4d672)
├── content/       # voices, prompt templates, DISCLOSURE.md, REPLY_POLICY.md (t_cf36de1e)
├── backend/       # FastAPI + SQLModel + worker queue (t_4b94b9ae)
├── frontend/      # React/Vite dashboard (t_4b94b9ae)
└── scripts/       # check_env.sh (t_a2ada28c), egress-block harness, ops scripts
```

## Non-negotiables (summary — see GUARDRAILS.md for the normative text)

- **H1** local inference only, zero cloud calls, zero telemetry
- **H2** official Graph API only; no scraping / private APIs / browser automation / proxying / farming / ban evasion
- **H3** AI disclosure on every bio, post, and story; personas never claim to be human
- **H4** nothing publishes, replies, or comments without explicit human approval; batch-approve yes, auto-approve no
- **H5** adults, non-explicit, no real-person or celebrity likeness
- **H6** no dark patterns; optimize craft, not follower dependency
- **H7** no auto-DMs, no unsolicited third-party comments; inbound is read-only moderation

Spec written by @pm under kanban task `t_95e78e07`. Cross-task doc contract: ARCHITECTURE.md §11.
