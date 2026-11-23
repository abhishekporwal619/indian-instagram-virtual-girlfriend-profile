# indian-instagram-virtual-girlfriend-profile

A **fully-local, openly-labeled, approval-gated** studio for multiple fictional AI character
personas on Instagram. Every persona has a locked visual identity and voice, its own draft
pipeline, and its own user-owned Instagram Business/Creator account. Nothing publishes without an
explicit human approval.

> **Normative docs:** `docs/GUARDRAILS.md` (hard constraints H1–H7) → `docs/ARCHITECTURE.md` →
> `docs/MILESTONES.md`. If anything here conflicts with GUARDRAILS, GUARDRAILS wins.

---

## What this is

- **Local inference only** — text (llama.cpp), image (ComfyUI/SDXL), face scoring (InsightFace).
  Zero cloud model calls, zero telemetry.
- **Official Instagram Graph API only** — no scraping, no private APIs, no browser automation.
- **AI disclosure everywhere** — bio, caption, story, burned-in image label, C2PA-style sidecar.
- **Human approval gate** — batch-approve a queue; auto-approve does not exist.
- **No dark patterns** — no love-bombing, guilt, urgency, or dependency optimization.
- **Adults, non-explicit, no real-person likeness.**

## Layout

```
├── docs/       GUARDRAILS, ARCHITECTURE, MILESTONES, LOCAL_STACK, DEPENDENCY_MAP,
│               CONSISTENCY_RUBRIC, RUNBOOK
├── assets/personas/<slug>/   identity_kit.json, reference sheet, 12-shot matrix, brand kit
├── content/    voices/, prompts/, DISCLOSURE.md, REPLY_POLICY.md, samples/, calendars/
├── backend/    FastAPI + SQLModel + local worker queue + services + tests
├── frontend/   React/Vite dashboard (light theme)
└── scripts/    check_env.sh, bootstrap_models.sh, inventory.py, render_reference.py,
                render_matrix.py, ref_self_check.py, egress_block_test.py,
                generate_samples.py, sync_kits.py
```

## Quick start

**One command** (idempotent; starts only what is down, in RUNBOOK order, and prints per-service
HTTP health):

```bash
make start                      # http://127.0.0.1:5173
make status                     # ports + HTTP + recorded PIDs
make stop                       # stop only services this launcher started
```

Equivalent script: `bash scripts/start_studio.sh`. It runs `scripts/check_env.sh` first, then
starts the local LLM (`:18435`) → ComfyUI (`:8188`) → backend (`:8000`) → dashboard (`:5173`).
Logs and PIDs live in `logs/`. ComfyUI runs with `--lowvram` on this machine (RTX 4070 Super,
~3.6 GB free VRAM); if the CUDA torch install is replaced with a CPU-only build, pass `--cpu`
in `scripts/studio_ctl.py`. The ComfyUI standalone env needed
`torch==2.12.1+cu130`, `torchvision==0.27.1+cu130`, `torchsde` and the helper packages at the
versions reported by `/system_stats` — `scripts/check_env.sh` now fails hard if torch is missing.

**Restart persistence:** Windows scheduled task `HermesStudio_KeepAlive` runs the same idempotent
launcher every 5 minutes, so the stack comes back after a reboot/Hermes restart. Trade-off: this
also auto-starts the CPU LLM and GPU ComfyUI at logon. To stop that behaviour,
`schtasks /Change /TN HermesStudio_KeepAlive /DISABLE` (re-enable with `/ENABLE`).

### Manual startup (same order)

```bash
bash scripts/check_env.sh

# 1. local model services
#    text: llama.cpp on 127.0.0.1:18435 (see backend/.env) or the Hermes runtime on :18434
#    image: ComfyUI headless on 127.0.0.1:8188 (docs/LOCAL_STACK.md §7)

# 1b. one-time model/node download (network allowed for downloads only)
bash scripts/bootstrap_models.sh        # SDXL + comfyui-ipadapter-plus + IP-Adapter weights
#     then restart ComfyUI so it loads the node

# 2. backend (FastAPI + worker)
make -C backend install
make -C backend dev          # http://127.0.0.1:8000

# 3. dashboard
make -C frontend dev         # http://127.0.0.1:5173

# 4. tests
make test
```

### Rendering identity anchors and the regression matrix

The canonical reference sheet is the identity anchor, so it must be **one face**. The front view is
drawn once with `fixed_seed`; every other view is then conditioned on it with IP-Adapter.

```bash
# canonical sheets (front = fixed seed, the rest = ip_adapter anchored on front)
scripts/render_reference.py --force --identity-mode ip_adapter

# 12-shot regression matrix (pose x lighting x outfit, anchored on the front ref)
scripts/render_matrix.py --force --identity-mode ip_adapter

# self-consistency of a sheet (the four views should agree; ~0.6+ mean is healthy)
scripts/ref_self_check.py
```

`ImageClient` picks `ip_adapter` automatically whenever the node is loaded **and** a rendered
front anchor exists; otherwise it falls back to `fixed_seed`. Renders below 1024px are refused
because SDXL-base duplicates the subject into side-by-side figures at smaller sizes.

## Three personas

| Slug | Name | City | Craft | Handle |
|---|---|---|---|---|
| `ananya-iyer` | Ananya Iyer | Bengaluru | chef + recipe diary | `@ananya.cooks` |
| `meera-sharma` | Meera Sharma | Mumbai | illustrator + zines | `@meera.draws` |
| `zoya-khan` | Zoya Khan | Lucknow | Urdu literature + calligraphy | `@zoya.reads` |

## Tests

`backend/tests/` includes the mandatory guardrail suite:
`test_netguard.py` (egress blocked), `test_offline.py` (full generation with egress denied),
`test_state_machine.py` (publish blocked without approval; disclosure required; only `user` decides),
`test_audit.py` (hash chain + tamper detection), `test_content_pipeline.py` (scoring/retry/dedupe),
`test_labeling.py`, `test_scheduler.py` (drafts only), `test_inbound.py` (untrusted data).

## Status

| Milestone | State |
|---|---|
| M1 local generation + identity consistency | kits, reference sheets, 12-shot matrix, voices, samples |
| M2 dashboard + approval queue | FastAPI + worker + React dashboard + guardrail tests |
| M3 gated Graph API publishing | scheduler, dry-run publisher, RUNBOOK |

Spec written by @pm under kanban task `t_95e78e07`; cross-task doc contract: ARCHITECTURE.md §11.
See `docs/MILESTONES.md` and `docs/RUNBOOK.md`.
