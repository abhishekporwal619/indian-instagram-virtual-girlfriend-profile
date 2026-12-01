# Local Studio Runbook (operator)

Use this to start, stop, verify, back up, or restore the local studio without guesswork. Every path below is relative to the repository root.

**Host note (verified 2026-11-28):** this Windows/git-bash host has **no `make`**. The `Makefile` targets still work on hosts that have `make`, but the commands below use the direct equivalents that were executed during ST-24.

## 1. One-command startup / shutdown / status

```bash
bash scripts/start_studio.sh            # start services in dependency order
bash scripts/start_studio.sh status     # print port/HTTP/PID table
bash scripts/start_studio.sh stop       # stop services
```

Order is LLM (18435) -> ComfyUI (8188) -> backend (8000) -> frontend (5173).
`status` probes `/api/health` for the backend (fixed in ST-24; the old `/health` probe returned 404).

Startup waits for health with per-service timeouts and reports which prerequisite is missing; it never prints secret values.

**Direct equivalents (if you do not use the script):**

```bash
# LLM (llama-server)
"/c/Users/Abhishek Porwal/AppData/Local/hermes/tools/llamacpp-cuda-12144-win32-x64/llama-server.exe" \
  -m "/c/Users/Abhishek Porwal/AppData/Local/hermes/models/Qwen3.5-9B-Q4_K_M.gguf" \
  --host 127.0.0.1 --port 18435 --api-key-file data/.studio_llm_key \
  --alias studio-llm -ngl 0 -c 8192

# ComfyUI
"/c/Users/Abhishek Porwal/AppData/Local/Comfy-Desktop/ComfyUI-Installs/ComfyUI/standalone-env/python.exe" \
  "/c/Users/Abhishek Porwal/AppData/Local/Comfy-Desktop/ComfyUI-Installs/ComfyUI/ComfyUI/main.py" \
  --listen 127.0.0.1 --port 8188 --lowvram --disable-auto-launch

# Backend
./.venv/Scripts/python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000

# Frontend
cd frontend && npm run dev
```

## 2. Environment checks

```bash
bash scripts/check_env.sh
```

Checks: venv, Node/npm, `frontend/node_modules`, GGUF file, LLM API key file, ComfyUI, `data/studio.db`, required `.env` keys, `scripts/egress_guard.py`, and `tools/model_allowlist.json`. It prints key names only, never values.

Required `.env` keys: `STUDIO_LLM_BASE_URL`, `STUDIO_LLM_MODEL`, `STUDIO_LLM_API_KEY`, `STUDIO_COMFY_BASE_URL`, `STUDIO_DRY_RUN`. See `docs/LOCAL_STACK.md` for details.

### Stale processes: restart after every backend edit

`scripts/studio_ctl.py restart` must run after **any** `backend/app` change, not just after a dependency change. The API keeps the old module in memory, so a fixed endpoint keeps returning the old payload and the fix looks missing. This has bitten this project twice; treat "the fix is not visible" as "restart first, then re-read".

```bash
PYTHONPATH=. .venv/Scripts/python.exe scripts/studio_ctl.py restart backend frontend
```

Verify the restart actually landed by comparing a field you just changed in `curl -s http://127.0.0.1:8000/api/health` before debugging the code.

### Scheduler (draft cadence) semantics

`backend/app/services/scheduler.py` registers exactly one job per active persona with an enabled cadence. Three rules matter operationally:

1. **Arming is an explicit operator action.** `STUDIO_ARM_SCHEDULER` is the shipped default and is `false`: jobs are registered *paused*, `next_run_time` is `null`, and `/api/schedules` reports `blocked_by: ["scheduler_disarmed", "job_registered_paused"]`. To arm, use the Schedule tab (checkbox + **Arm scheduler**) or:

   ```bash
   curl -s -X POST -H "Content-Type: application/json" \
     -d '{"armed":true,"confirm":true}' http://127.0.0.1:8000/api/system/scheduler
   ```

   `confirm:true` is mandatory (422 without it) and the choice is persisted in SQLite, so it survives a restart and wins over the env default. Every change appends an audit row (`scheduler_arm_change`). `GET /api/system/scheduler` returns `switch_armed`, `armed_jobs`, `will_fire` and each job's `next_run`. Arming is refused (409) while the global kill switch is on.
2. **The job only generates drafts.** `_run_job` writes text + image drafts into the approval queue and never publishes. Publishing still requires an explicit approved action through the Graph API path.
3. **`cadence.enabled` and `cadence.time` are live.** `PATCH /api/schedules/{slug}` calls `sync_jobs` immediately (no restart): `enabled: false` removes the job, `time` sets the first fire slot (UTC `HH:MM`), `every_days` sets the interval. A cadence edit that does not change `/api/schedules` output is a bug, not a UI lag.

### Local TTS voiceover (IndicF5 for Hindi + Hinglish, Chatterbox for English, Kokoro + Piper fallbacks, offline)

There are four local engines, all loopback-only. **IndicF5 (ai4bharat)** owns Hindi and
Hinglish: it is the only engine whose Devanagari transcribes word-exact, and a romanised
Hinglish line is transliterated to Devanagari before it reaches this engine. **Chatterbox
multilingual v2** carries English, and Hinglish that is mostly English (cloned reference,
exaggeration dial, GPU). **Kokoro 82M** is the CPU fallback for both languages. **Piper**
is the small English-only last resort. None has a cloud path.

```bash
bash scripts/bootstrap_models.sh          # step [6] fetches Piper + en_US-lessac-medium
bash scripts/bootstrap_kokoro.sh          # ~1 GB CPU venv at models/kokoro/.venv + 330 MB weights
bash scripts/bootstrap_chatterbox.sh      # optional: ~3.2 GB model + isolated GPU venv
bash scripts/bootstrap_indicf5.sh         # Hindi: ai4bharat fork of f5_tts + 1.4 GB checkpoint
bash scripts/start_studio.sh restart      # starts indicf5 (:8003), kokoro (:8002), chatterbox (:8001) when present
curl -s http://127.0.0.1:8003/health      # indicf5: ok/loaded/device/ref/config/languages
curl -s http://127.0.0.1:8002/health      # kokoro: ok/loaded/device/voices/error
curl -s http://127.0.0.1:8001/health      # chatterbox: ok/loaded/device/error
```

The IndicF5 service binds `127.0.0.1:8003`, is Hindi-only (`language_id: "hi"`; anything
else is a `400` so a Hinglish line cannot silently get a mangled take), loads lazily and
ships the one verified config (`nfe_step=48, cfg_strength=2.0, speed=0.92, sway=-1.0`).
**Voice frozen 2026-11-30:** reference `models/indicf5/ref/uzc-hi-ref.wav` + its 126-char transcript,
approved render `workspace/voice_samples/indicf5-uzc-voice-T1.wav`. Do not re-audition references or
re-tune the four knobs — a line that sounds off gets a seed re-roll, not a new config. Decision record
and measured numbers: `docs/VOICE_FINAL_INDICF5.md`.
Its assets are shared with the audition workbench via `STUDIO_INDICF5_HOME`
(default `C:/HERMES/chatterbox-spike/f5`), which must contain `weights/indicf5-orig.safetensors`,
`indicf5_repo/f5_tts` (**the ai4bharat fork — PyPI f5-tts 1.2.x renders babble**) and `vocab.txt`.
Hinglish in Devanagari script is word-exact on this engine; romanised Hinglish is not — so
`auto` transliterates romanised Hinglish to Devanagari in `backend/app/services/translit.py`
(a curated dictionary of the words chat actually uses, then deterministic rules) and renders
it here. Measured on `Aaj mausam kitna accha hai na? Chalo thodi der baithte hain phir coffee
peete hain.`: Chatterbox returns `आज माउजम कितना आचा हाई ना… दरबाई थाईन`, IndicF5 after
transliteration returns the sentence word-exact. Lines that carry real English sentences stay
on Chatterbox (its English is native; transliterating `girlfriend` gives `गिर्ल्फ़्रिएन्द`) —
the gate is `translit.english_leak_ratio() <= 0.2`. Switch the whole behaviour off with
`STUDIO_TTS_HINGLISH_VIA_INDICF5=false`.

The Kokoro service binds `127.0.0.1:8002` and pulls `hexgrad/Kokoro-82M` into
`models/kokoro/hf`; the bootstrap warms that cache (config + `af_heart` + `hf_alpha`), and
the server also warms it in a background thread at boot. Built with the master chain in
`scripts/kokoro_server.py`: no presence boost, 400–630 Hz tucked, 220 Hz chest shelf,
2.5:1 compression, −16 LUFS. **Do not** pass a Piper voice id (`en_US-lessac-medium`) to
Kokoro — HF 404s on `voices/<name>.pt`; the backend now drops any non-`af_/am_/hf_/hm_` id.

The Chatterbox service binds `127.0.0.1:8001`, loads the checkpoint lazily on the first
render, and is started by `studio_ctl.py` only when its venv and all six weight files
exist. If it is absent the studio still starts; the Voice tab shows the fallback instead
of breaking. `models/chatterbox/` is intentionally outside the repository's tracked files.

Step `[6]` of `bootstrap_models.sh` is idempotent: `piper.exe` is checked at exactly 509,952 B and each voice file is skipped when non-empty, so a re-run prints `present` and downloads nothing. Use `en_US-lessac-medium`; the `en_US-amy-medium` that may be lying beside it **aborts** on the 2023.11 runtime (`"aɪ" is not a single codepoint`).

```bash
curl -s http://127.0.0.1:8000/api/voice/status     # enabled/available/binary_present/voice_present/error
curl -s http://127.0.0.1:8000/api/voice/clips      # newest-first, max 50
curl -s -X POST -H "Content-Type: application/json" \
  -d '{"text":"Two minutes of your morning, that is all I need.","persona_slug":"ananya-iyer"}' \
  http://127.0.0.1:8000/api/voice/preview
curl -s http://127.0.0.1:8000/api/voice/videos     # local video drafts under assets/
curl -s -X POST -H "Content-Type: application/json" \
  -d '{"video":"assets/personas/ananya-iyer/generated/draft_video.mp4","audio":"assets/audio/voiceover-4757b3d853.wav"}' \
  http://127.0.0.1:8000/api/voice/mux               # local draft MP4 under assets/reels/
```

Or use the **Voice** tab. Output lands in `assets/audio/voiceover-<digest>.wav` and is served from `/assets/audio/…` (also through the `:5173` proxy). Naming is `sha1("<engine>:<language>:<mood>:<voice>:<sanitized text>")[:10]`, so the same request never renders twice — and switching only the mood produces a new clip instead of silently reusing the previous one.

Operational rules:

1. `available:false` with `error` naming `bootstrap_models.sh step [6]` means the runtime or the voice file is missing — run the bootstrap, then restart the backend (`/api/voice/status` is read live, but a missing engine that was installed mid-flight still needs the restart to pick up the derived paths).
2. Preview writes **no** database rows and queues nothing. Nothing is uploaded, nothing is published. Kill switch on → `409 kill switch is active`.
3. Rejections are deliberate: whitespace-only → `422 text is required`; emoji/control-only → `422 nothing to speak: the text is empty after cleaning`; over `tts_max_chars` (1200) → `422 text is N characters; the local voice accepts at most 1200`.
4. `tts_max_chars` (1200) and `tts_timeout_s` (120) are in `backend/app/config.py`; the Voice tab's script box mirrors the character cap.
5. Measured Piper CPU real-time factor is 0.0419 (~24× realtime) — no GPU for Piper. **Chatterbox is GPU-bound** (torch 2.6.0+cu124, RTX 4070 SUPER): first render pays the lazy checkpoint load, later renders reuse the loaded model. Voiceover is rendered locally; **reel assembly is now a local draft step**: `/api/voice/mux` muxes a rendered WAV onto an existing video in `assets/` and writes `assets/reels/reel-<digest>.mp4`. Kill switch → 409, ffmpeg missing → 503, path outside `assets/` → 422. Nothing is uploaded, approved or published, and `feature_video` stays `false`.
6. `engine` is one of `auto` (default) | `indicf5` | `kokoro` | `chatterbox` | `piper`. `auto` routes by language: Hindi and Hinglish → IndicF5 (`:8003`, Hinglish transliterated first, then Chatterbox, then Kokoro), English → Chatterbox (`:8001`, then Kokoro, then Piper). Hindi with no expressive engine running is a hard `503`, never an English voice. Asking for `indicf5` with a language it cannot speak (`en`) is a `503`, not a silent downgrade.
7. Kokoro ignores any voice id that is not `af_*`/`am_*` (English) or `hf_*`/`hm_*` (Hindi) and falls back to the pinned `af_heart`/`hf_alpha`, so a persona's Piper voice cannot break the render. Tune the pins with `STUDIO_KOKORO_VOICE_EN` / `_HI` and the Hindi F0 spread with `STUDIO_KOKORO_F0_HI` (default 1.25), and every pause with `STUDIO_KOKORO_PAUSE` (1.0 = conversational).
8. The service trims Kokoro's own 0.6–0.9 s per-clause tail before inserting one pause (`PAUSE_AFTER`: 0.30 s full stop, 0.34 s question, 0.32 s danda, then × mood scale). Never append a fixed silence block on top of a clause — that is what made sentence gaps 1.3 s and read as stalling.
7. Hindi and Hinglish never silently degrade to English Piper. If Chatterbox is unhealthy those requests fail `503` with `expressive engine … start it with …` rather than returning an English voice reading Devanagari or romanised Hindi. Hinglish is transliterated to Devanagari and spoken with `language_id="hi"`.
8. `language` is `en` | `hi` | `hinglish`; `mood` is one of `neutral warm playful excited calm serious`, mapped to `exaggeration`/`cfg_weight`/`temperature`. A mood preset is a **delivery dial, not an emotion classifier** — the wording still carries most of the feeling. Unknown language or mood → `422`.
9. Delivered WAVs are `pcm_s16le`, 22050 Hz, mono, 16-bit.

## 3. Health and readiness checks

```bash
curl -s http://127.0.0.1:8000/api/health          # liveness/config
curl -s http://127.0.0.1:8000/api/system/health   # deep health: DB/disk/GPU/ffmpeg/scheduler
curl -s http://127.0.0.1:8000/api/system/settings # read-only effective settings
curl -s http://127.0.0.1:8000/api/system/scheduler # arming switch + real next_run per job
```

`GET /health` (without `/api`) is **not** a route and returns 404; use `/api/health`.

The System tab also reads these working endpoints:

```bash
curl -s http://127.0.0.1:8000/api/system/backups
curl -s "http://127.0.0.1:8000/api/system/logs?lines=2"
```

## 4. Settings edits and reload

Settings are **read-only** in `/api/system/settings`. To change them:

1. Edit `backend/.env` directly.
2. `curl -X POST http://127.0.0.1:8000/api/admin/reload`
3. Verify with `curl -s http://127.0.0.1:8000/api/system/settings`.

Do not claim an edit worked until step 3 shows the new value. The web UI does not write settings.

### Optional local PIN (R7)

`STUDIO_PIN=...` in `backend/.env` gates **every** `/api` call except `/api/auth/status`
with the `X-Studio-PIN` header. Leave it unset for single-user loopback use. To enable:

1. Add `STUDIO_PIN=<your-pin>` to `backend/.env`.
2. Restart the backend (`scripts/studio_ctl.py restart backend`). Settings are cached.
3. Confirm `curl -s http://127.0.0.1:8000/api/auth/status` returns `{"required":true}`.
4. The UI shows a PIN form on load; the browser keeps the PIN in `sessionStorage` only.

This is a convenience lock for a shared localhost, not internet-facing authentication:
the studio still binds loopback only and has no TLS, accounts or rate limiting.

### Manual export bundle (C3/R5)

`POST /api/export/bundle` with `{"ids":[...]}` downloads a ZIP containing only **approved**
items with their labelled asset, caption, C2PA sidecar, per-item metadata and an audit-chain
verdict. The UI exposes per-item and bulk "Export" buttons under Content. Nothing is uploaded;
posting remains a human action with the visible AI label intact.

## 5. Tests and build gates

```bash
./.venv/Scripts/python.exe -m pytest backend/tests -q   # 256 backend tests (including PIN, export-bundle, scheduler-arming, backup-manifest and local-TTS gates)
cd frontend && npm test                                 # Vitest smoke tests
cd frontend && npm run build                            # prebuild runs npm test, then Vite build
```

`npm run build` has a real `prebuild` gate (ST-23). `make test` and `make test-backend` run backend tests only where `make` exists; use the explicit frontend commands above.

Smoke tests mock `api.js` and `JobMonitor.jsx` only; they do not write to the DB, call the LLM, or publish.

## 6. Browser walk (a11y / visible features)

Open `http://127.0.0.1:5173`. Tab through the Studio sections nav; the focused control must show a visible ring in both day and night themes. Activate a tab with Enter and confirm `aria-current="page"` follows. The theme switcher has role `menu` and labelled `menuitem` buttons.

## 7. Seed and M3 dry run

Persona seeding happens at backend startup: `backend/app/main.py::seed_personas()` loads `backend/app/seed.py::SEED_PERSONAS` on an empty DB. There is no `scripts/seed_personas.py`.

`scripts/sync_kits.py` materialises brand/kit files from an older inline template. **Do not run it as routine verification:** in this tree it overwrites curated `label.md` and `identity_kit.json` files with stale values (the owner decision in the committed label was lost and was restored during ST-24). It was given a guard to skip personas without an active kit, but its output still needs review before committing.

`dry_run_all.py` is a strict verification, not a friendly demo:

```bash
./.venv/Scripts/python.exe scripts/dry_run_all.py
```

For **each active persona** it needs one pending draft and one stored credential; otherwise it reports `FAIL <slug>: no pending draft` / `no AccountCredential` and exits 1. It approves one draft, calls the dry-run publisher (`sent=False`), appends audit rows, and writes `content/samples/dry_run_all.json`. No real publish occurs. `st14-verification` is a leftover test persona; set it to `killed` or ignore it — the final pass used three active pinned personas.

## 8. Backup / restore (and the real limits)

Backup endpoint:

```bash
curl -X POST -H "Content-Type: application/json" \
  -d '{"note":"manual checkpoint"}' \
  http://127.0.0.1:8000/api/system/backup
curl -s http://127.0.0.1:8000/api/system/backups
```

`POST /api/system/backup` copies `data/studio.db` + `content/` into a SHA-256-manifest-backed directory under the repo-root `backups/` directory (created during ST-24 as `backups/backup-20261127T201448Z-c3d3ec/`, then removed after the failed restore probe). It does **not** copy `data/.token_key`, and both the response and the backup's `meta.json` now say so explicitly (`token_key_included: false` + `token_key_note`). If you need to move encrypted credentials to another machine, back up that key separately by hand.

Restore endpoint:

```bash
curl -X POST -H "Content-Type: application/json" \
  -d '{"name":"<backup-name>","confirm":true}' \
  http://127.0.0.1:8000/api/system/restore
```

Restore validates hashes and refuses to overwrite newer audit/content rows without `force=true`. **ST-24 finding:** on this Windows host, restore creates valid staged files but fails at `os.replace` with `PermissionError [WinError 5] ... studio.db.restore-* -> studio.db`. The live DB stayed intact (`PRAGMA integrity_check = ok`, `/api/audit/verify` ok); the staged `data/studio.db.restore-*` and `.content.restore-*` files were removed after the failed probe. Treat restore as **blocked on Windows** until the replace strategy is fixed.

## 9. Known blocked or partial features

- Web fallback live publish is blocked by a mocked Graph API in this local stack. Real publishing requires the actual Instagram Graph API with a connected Business/Creator account; no scraping or browser automation is implemented.
- Identity-kit matrix: `GET /api/identity-kits` returns 3 kits, but none currently has `canonical_refs.views`, so `POST /api/identity-kits/{id}/run` returns 400. The endpoint is reachable; matrix generation is not exercised by the seed.
- Generated LLM caption drafts may carry a placeholder `image_url` (`http://127.0.0.1:8000/assets/` with no asset path). Dry-run passes because it logs the payload without sending; real publish needs a real image asset.
- Backup does not include `data/.token_key` (see section 8).
- Voiceover is local render + local draft assembly: the **Voice** tab and `/api/voice/preview` produce a WAV; `/api/voice/mux` (and the Voice tab's "Assemble reel MP4" button) writes a draft MP4 under `assets/reels/`. No voice is attached to a content item automatically, nothing is uploaded, and `feature_video=false` stays. See section 2 and `docs/CTO_ASSESSMENT_AND_PLAN.md` section 18.

## 10. ST-24 verification command set (executed, real output in `docs/verification/FINAL-PHASE2-7.md`)

These are the commands that were actually run during the final pass. They are also in `docs/verification/owner_walkthrough.sh`.

```bash
bash scripts/start_studio.sh status
curl -s -w '\nHTTP:%{http_code}\n' http://127.0.0.1:8000/api/health
bash scripts/check_env.sh
./.venv/Scripts/python.exe -m pytest backend/tests -q
npm --prefix frontend test
npm --prefix frontend run build
./.venv/Scripts/python.exe scripts/egress_block_test.py
./.venv/Scripts/python.exe scripts/dry_run_all.py
curl -s http://127.0.0.1:8000/api/audit/verify
curl -s http://127.0.0.1:8000/api/system/health
curl -s http://127.0.0.1:8000/api/system/settings
curl -s http://127.0.0.1:8000/api/system/backups
curl -s 'http://127.0.0.1:8000/api/system/logs?lines=2'
```

Manual/procedural commands that are **not** part of that verification set (downloads, forced re-renders, model flashing, destructive restores) remain operator actions and are recorded as unverified in the final report rather than claimed as passing.
