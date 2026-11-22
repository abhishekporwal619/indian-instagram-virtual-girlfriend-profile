# RUNBOOK.md — operating the studio (task `t_504f1e46`)

Normative parent: `docs/GUARDRAILS.md`. Architecture: `docs/ARCHITECTURE.md` §10.
Stack + ports + startup order: `docs/LOCAL_STACK.md` §7.

---

## 1. Prerequisites

- Run `bash scripts/check_env.sh` — it must exit **0** before anything else.
- Free disk ≥ 60 GB; ≥ 6 GB free VRAM for image work (close Wallpaper Engine / NVIDIA Broadcast /
  browsers if `check_env.sh` reports low VRAM).
- The llama.cpp text server and ComfyUI must be running locally (see §2).

---

## 2. Startup order

1. **`bash scripts/check_env.sh`** — hard gate.
2. **Text model** — the studio's local LLM. The default in `backend/.env` points at the dedicated
   CPU server on `127.0.0.1:18435`; the Hermes local runtime server on `127.0.0.1:18434` also works.
   Start the 18435 server with:

   ```bash
   cd "$LOCALAPPDATA/hermes/models"
   "$LOCALAPPDATA/hermes/tools/llamacpp-cuda-12144-win32-x64/llama-server.exe" \
     -m Qwen3.5-9B-Q4_K_M.gguf --host 127.0.0.1 --port 18435 --alias studio-llm -ngl 0 -c 8192
   ```

   `-ngl 0` keeps text on CPU so diffusion keeps the GPU. `--alias studio-llm` matches
   `STUDIO_LLM_MODEL` in `backend/.env`, so no `.env` edit is needed. If caption/reply generation
   fails with `ConnectError 10061`, this server is simply not running — start it and retry.
3. **ComfyUI** — headless on `127.0.0.1:8188` (see `docs/LOCAL_STACK.md` §7 for the exact command).
4. **Backend + worker** — `make -C backend dev` (FastAPI on `127.0.0.1:8000`, worker thread inside).
5. **Dashboard** — `make -C frontend dev` (`http://127.0.0.1:5173`).
6. **Live tokens** — only if you deliberately enable them (§5). Default is dry-run.

> The dashboard is served by Vite, which proxies `/api/*` to the backend. Open
> `http://127.0.0.1:5173`.

---

## 3. Approval workflow (the human gate)

1. Generation (manual or scheduled) produces **drafts** and puts them in the approval queue.
2. Open the **Approval queue** tab. Each row shows kind, preview, consistency score and disclosure.
3. **Approve** / **Reject** individually, or select all and **Batch approve** / **Batch reject**.
   Batch approval is the intended minimum-interference mode.
4. Unreviewed drafts **expire after 7 days** (`ApprovalQueue.expires_at`) and remain visible as
   expired until reviewed; the scheduler never auto-approves them.
5. Only `"user"` can decide. There is no auto-approve code path, hidden flag, or default.
6. Rejections can carry a note; the note is written to the audit log.

**Publish** is a separate, explicit action on an approved item (Content tab → Publish). It is
dry-run by default (§5).

---

## 4. Kill switches

- **Global:** Overview tab → *Global kill ON/OFF* (or `POST /kill-switch {"global_kill": true}`).
  Halts generation, scheduling and publishing for every persona.
- **Per persona:** Personas tab → *Kill* / *Revive* (or `POST /kill-switch {"persona_slug": ...}`).
  `Persona.status=killed` halts that lane only.
- Every kill-switch change writes an audit row (`action=kill_switch`).

---

## 5. Publishing

- **Dry-run is the default.** `POST /publish/{id}` builds the exact Graph API payload, writes it to
  the audit log (`action=dryrun_publish`) and **sends nothing**. This is the ONLY shipping behavior
  under the current architecture (fully-local/zero-cloud per GUARDRAILS H1).
- **Live mode** is a deliberate per-persona switch but currently **unreachable** without a public URL:
  1. Store a credential: `POST /credentials/{persona_slug}` with the IG Business/Creator account id
     and a long-lived token (encrypted at rest with Fernet; key in `data/.token_key`).
  2. Enable live: `POST /credentials/{persona_slug}/live?live=true`
  3. The credential is `dry_run_only=false` for that persona only.
  4. **Requirement:** `settings.public_media_base_url` must be set to a public `https://` URL.
  5. Live publishing is currently restricted to dry-run behavior unless a public URL is configured.
- **Rate limits + backoff:** the client is a token bucket (100/hour) and honours `Retry-After` with
  exponential backoff + jitter on HTTP 429. A 429 is never retried immediately.
- **Live publishing flow (for future use):** when live mode is re-enabled with a public URL:
  1. Create media container: `POST /{ig_user_id}/media` with image_url, caption
  2. Publish container: `POST /{ig_user_id}/media_publish` with media_id to make it live
  3. On success, item status transitions to `published` with `published_as` set to the IG media id.
  4. On failure (non-2xx), the item remains in its previous state and the error is logged.
- **Revoke** a token immediately if compromised (§8).
- Every publish/dryrun-publish writes an audit row with the payload hash.

---

## 6. Instagram platform-policy compliance checklist

- [ ] Official **Instagram Graph API** only. No scraping, private/mobile API, browser automation,
      proxy rotation, account farming, or ban evasion (H2).
- [ ] Each persona uses a **Business/Creator account the user owns**, with its own token
      (strict 1:1, never shared).
- [ ] **AI disclosure** on the bio and on every post/story; personas never claim to be human (H3).
- [ ] **No follow/unfollow automation, no comment automation on third-party posts, no DM
      automation** (H7). Inbound is read-only moderation input.
- [ ] No third-party growth tools; no engagement-bait or dependency optimization (H6).
- [ ] Publishing only after explicit human approval (H4); dry-run by default.

---

## 7. Prompt-injection threat note

Inbound comments/DMs are **untrusted data** (ARCHITECTURE §8). The studio:

- never concatenates inbound text into a system prompt or tool instruction — it is fenced and
  prefixed (`services/inbound.py::sanitize`);
- never auto-sends a reply (suggested replies are drafts requiring approval);
- renders inbound as plain text in the dashboard.

**Before enabling live tokens**, run a **cerberus read-only review** of the inbound-handling code
paths (`services/inbound.py`, `main.py` `/inbox*`) and of the publisher's outbound surface. Do not
enable live tokens on trust alone.

---

## 8. Incident response

| Incident | Response |
|---|---|
| **Token compromise** | Revoke immediately (`POST /credentials/{slug}/revoke` or the credentials service), rotate the token in Meta Business Suite, read the audit log for `credential_use`/`publish` rows, kill the persona. |
| **Identity drift** | Compare the rolling consistency mean; if it dropped > 0.05, regenerate the reference sheet, bump `IdentityKit.version`, re-run the 12-shot matrix, and mark the old kit `superseded`. |
| **Platform action on an account** | Kill the persona, halt publishing, export the audit log, escalate to the human owner. |
| **Offensive/unsafe render** | The safety filter rejects before labelling; if one slips through, reject the draft with a note (audit). |
| **Egress attempt** | The netguard records it in `BLOCKED_ATTEMPTS`; investigate the dependency/path. |

---

## 9. Metrics we report (and what we deliberately do not)

Reported: content totals, published/rejected counts, **consistency mean/min**, approval throughput,
pending approvals, audit rows.

**Never** reported: streaks, response latency, per-follower intimacy, retention/dependency proxies,
or any addiction metric (H6). The dashboard enforces this by construction.

---

## 10. Maintenance

- **Model update:** record the new `model_hash` on the kit, re-run the 12-shot matrix
  (`scripts/render_matrix.py`), and only then mark the kit active.
- **Backup:** `data/studio.db` + `assets/` + the audit log. The audit chain is verifiable with
  `GET /audit/verify`.
- **Reference sheets:** re-render with `scripts/render_reference.py` if the checkpoint changes.
- **Content samples:** regenerate with `scripts/generate_samples.py` (local model).

Signed: `@orchestrator` (task `t_504f1e46`) · 2026-11-21.
