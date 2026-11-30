# LOCAL_STACK.md — Fully-Local Inference Stack (task `t_a2ada28c`)

Project: `indian-instagram-virtual-girlfriend-profile`
Status: **canonical stack spec v1.** Normative parent: `docs/GUARDRAILS.md` (H1 = local inference only, zero cloud, zero telemetry).
Generated: 2026-11-21 from `scripts/inventory.py` on `DESKTOP-EESJH37`.

---

## 1. Measured hardware (this machine)

| Component | Value |
|---|---|
| OS | Windows 11 (10.0.26320), AMD64 |
| CPU | Intel Core i5-14600KF, 14 cores / 20 threads |
| RAM | 31.8 GB total (~16 GB free at audit time) |
| Disk (C:) | 930 GB total, ~244 GB free |
| GPU | **NVIDIA GeForce RTX 4070 SUPER (laptop), 12,282 MiB VRAM** |
| Driver / CUDA | NVIDIA 621.14, CUDA UMD 13.5 |
| Python | 3.12.3 (project venv), 3.14.6 (system), 3.13.12 (ComfyUI standalone) |
| Node | v24.19.0 |
| ffmpeg | 9.0.2 (gyan.dev essentials) |
| llama.cpp | CUDA build present at `%LOCALAPPDATA%\hermes\tools\llamacpp-cuda-12144-win32-x64\llama-server.exe` |
| ComfyUI | Comfy Desktop install at `%LOCALAPPDATA%\Comfy-Desktop\ComfyUI-Installs\ComfyUI` |

> VRAM note: at audit time ~8.5 GB was held by desktop apps (Wallpaper Engine, NVIDIA Broadcast,
> browser/compositor). Free VRAM was ~3.7 GB. **Before a generation run, close Wallpaper Engine /
> NVIDIA Broadcast / browsers** to return to ~10–11 GB free. `scripts/check_env.sh` treats
> `< 6 GB free` as a hard failure and prints this reminder.

---

## 2. VRAM budget table — concurrent LLM + diffusion

Assumptions: llama.cpp keeps the text model resident; ComfyUI loads the diffusion model on demand.
Numbers are typical fp16/Q4 footprints, not measurements.

| LLM (llama.cpp, resident) | Diffusion (ComfyUI, on demand) | Combined | Fits 12 GB? |
|---|---|---|---|
| Qwen3.5-9B Q4_K_M (~5.6 GB) | SDXL fp16 (~6.5 GB) | ~12.1 GB | **No** — 200 MB over; needs `--lowvram` or sequential |
| Qwen3.5-9B Q4_K_M (~5.6 GB) | SDXL `--lowvram` (~4.5 GB) | ~10.1 GB | Yes (tight) |
| Qwen3.5-9B Q4_K_M (~5.6 GB) | SD 1.5 fp16 (~4.0 GB) | ~9.6 GB | Yes |
| Qwen3.8-27B Q4_K (~16.8 GB, spills to RAM) | SDXL fp16 | >12 GB | **No** — run sequentially, LLM layers offloaded |
| 7B Q4_0 (~4.5 GB) | SDXL fp16 (~6.5 GB) | ~11.0 GB | Yes (tight) |
| — (no LLM) | Flux fp8 (~10–12 GB) | ~10–12 GB | Barely; not recommended with a resident LLM |
| — (no LLM) | Wan/LTX video (~12 GB+) | >12 GB | **No** — see section 5 |

**Policy.** The studio runs **one heavy model at a time**: the text LLM is resident on the
llama.cpp server; image jobs run on ComfyUI and the LLM is not used concurrently with a diffusion
load. `backend/app/config.py` enforces this by serialising image jobs and refusing a diffusion start
while a text job is in flight (`--lowvram` path). This keeps peak VRAM ≤ ~10 GB.

---

## 3. Text stack — llama.cpp (primary), Ollama (alternative)

**Chosen: llama.cpp `llama-server` (CUDA build) behind Hermes' local runtime.**

- Endpoint: `http://127.0.0.1:18434/v1` (OpenAI-compatible, `--jinja` templates enabled).
- Model store: `%LOCALAPPDATA%\hermes\models\`; presets in `%LOCALAPPDATA%\hermes\runtimes\llamacpp\presets.ini`.
- Auth: api-key file `%LOCALAPPDATA%\hermes\runtimes\llamacpp\.api_key`; the studio reads it from
  the environment (`LLAMACPP_API_KEY`) and **never** hard-codes it.

**Models that fit this machine (ranked):**

| Model | Size | Quant | VRAM | Verdict |
|---|---|---|---|---|
| `Qwen3.5-9B-Q4_K_M` | 5.6 GB | Q4_K_M | ~5.6 GB | **Primary.** Fast (~30+ tok/s), 65,536 ctx, non-reasoning, good instruction following. |
| `Huihui-Qwen3.8-27B-abliterated-Q4_K` | 16.8 GB | Q4_K | spills to RAM | **Secondary / long-form.** ~5 tok/s, 65,536 ctx, reasoning model. Use for creative drafts, not bulk caption generation. |
| `gemma-4-26B-A4B-it-QAT-Q4_0` | 14.4 GB | Q4_0 MoE (4B active) | ~14 GB | Not resident; would spill heavily. Not recommended. |
| `NVIDIA-Nemotron-3.5-Bolt-74B-A9B-24GB` | 22 GB | — | >12 GB | Vision-capable but too large; **excluded**. |

**Ollama** is a supported alternative (`ollama serve` on `127.0.0.1:11434`); the studio's
`TextClient` speaks the same OpenAI-compatible `/v1/chat/completions` protocol and only the base
URL changes. No cloud endpoint is used in either path.

**License:** Qwen / Gemma / Nemotron GGUFs are distributed under their respective model licenses
(see `docs/DEPENDENCY_MAP.md` section 4). Inference is local; no telemetry.

---

## 4. Image stack — ComfyUI + SDXL, identity-lock methods

**Chosen: ComfyUI (Comfy Desktop install) headless on `127.0.0.1:8188`.**
The studio drives it over its HTTP API (`/prompt`) with a small workflow JSON; it never shells out to
the desktop app.

### 4.1 Identity-consistency techniques compared

| Technique | How it works | VRAM cost | Consistency | Offline? | Verdict |
|---|---|---|---|---|---|
| **Fixed seed + canonical reference sheet** | One base seed + a locked face-descriptor prompt; the reference sheet is the visual anchor; every shot reuses the seed and the descriptor block. | 0 extra | Medium — pose/lighting changes drift the face | Yes | **Baseline only.** Measured on this rig: the four canonical views, drawn independently, are mutually **0.09–0.72** cosine similar (Meera 0.22 mean), so the 12-shot matrix scored 4/12, 0/12, 1/12. Not sufficient alone. |
| **IP-Adapter Plus (face reference)** | `ip-adapter-plus_sdxl_vit-h` + CLIP ViT-H conditions the UNet on the rendered **front** view, which is the identity anchor for every other render. | +3.4 GB on disk, ~+1.5 GB VRAM (offloaded) | High | Yes | **PRIMARY for identity-critical renders.** Installed and verified (`ImageClient.ip_adapter_available()`). The front view is generated once with `fixed_seed`, then all other views/shots are conditioned on it. |
| **Character LoRA (kohya_ss)** | Fine-tunes a small adapter on 10–20 reference images. | +~1 GB | Highest | Yes (training is CPU/GPU-heavy, ~30–60 min) | **Not used at v1.** Requires a training run per persona; revisit if IP-Adapter drift is still unacceptable. |
| **Textual inversion / embedding** | Learns a token for the face. | +~0.2 GB | Low–medium | Yes | Rejected — weaker than the above for faces. |

**Recommendation.** `fixed_seed` is the provenance baseline (deterministic, zero extra models); it is
what generates the anchor view. `ip_adapter` is then the primary mode for everything that must
match the persona's face, because the anchor supplies the identity the text descriptors cannot
hold. Both are offline; `ImageClient` exposes `identity_mode: "fixed_seed" | "ip_adapter"` and the
pipeline picks `ip_adapter` automatically whenever the node is loaded **and** a rendered front
anchor exists (falling back to `fixed_seed` otherwise). The 12-shot regression matrix in
`assets/personas/<slug>/matrix/` is the test that decides whether the fallback is needed (see
`docs/CONSISTENCY_RUBRIC.md`).

### 4.2 Models / assets to download (one-time, into the ComfyUI model dirs)

| Asset | Destination (ComfyUI-Shared/models/…) | Size | License |
|---|---|---|---|
| SDXL base 1.0 (`sd_xl_base_1.0.safetensors`) | `checkpoints/` | ~6.5 GB | OpenRAIL++ |
| SDXL VAE (`sdxl_vae.safetensors`) | `vae/` | ~330 MB | OpenRAIL++ |
| `RealESRGAN_x4plus_anime` | `upscale_models/` | ~65 MB | BSD-3 |
| IP-Adapter FaceID (`ip-adapter-faceid-plusv2_sdxl.bin`) + CLIP vision | `ipadapter/`, `clip_vision/` | ~1.5 GB | Apache-2.0 (IP-Adapter) |
| InsightFace `buffalo_l` (face embedding) | project `models/insightface/` | ~300 MB | InsightFace (non-commercial research) — see section 6 note |
| NSFW safety classifier | project `models/safety/` | ~100 MB | project-chosen, see section 6 |

`scripts/bootstrap_models.sh` downloads these **once** (network egress is allowed for model
download only; all *inference* is localhost). `scripts/check_env.sh` verifies each is present.

---

## 5. Video feasibility verdict

**Verdict: video generation is technically possible but not viable as a primary feature on this
machine; it ships behind a feature flag, OFF by default.**

| Model | Min VRAM (12 GB card) | Speed at 12 GB | Quality | Verdict |
|---|---|---|---|---|
| AnimateDiff (SD1.5) | ~6 GB | ~1–2 s/frame at 512×512, 16 frames ≈ 30 s | Low–medium | Possible, poor identity lock |
| SVD (SDXL) | ~10–12 GB | ~3–5 s/frame at 1024×576 | Medium | Borderline; OOM risk |
| LTX-Video / Wan 2.1 | ~12–16 GB | minutes per clip | Medium–high | **Infeasible** at 12 GB without heavy offload |

**Fallback (implemented):** a local **Ken-Burns / slideshow renderer** built on ffmpeg + Pillow
(`backend/app/services/video_fallback.py`). It animates approved stills (slow pan/zoom, cross-fade,
caption + disclosure overlay) into an MP4. No model weights, no VRAM, deterministic, offline. The
`video` module is registered behind `FEATURE_VIDEO=on` and is **off** unless the audit's verdict
changes; `Persona`/pipeline code refuses to schedule video jobs while the flag is off.

**UI (ST-16):** the Generate tab exposes `kind=video` only when `/api/health` reports
`feature_video=true` (env `STUDIO_FEATURE_VIDEO=1`). `frontend/src/JobMonitor.jsx` polls `GET
/api/jobs` and `GET /api/jobs/{id}` on a self-scheduling timeout, so the UI never blocks on a
model job. A produced MP4 returns `label: AI-GENERATED` and is burned-in with the disclosure;
failures keep the worker's verbatim reason (egress block, VRAM, ffmpeg) in both the row and the
selected-job panel.

---

## 6. Support models

- **Face embedding / consistency scoring:** InsightFace `buffalo_l` via `onnxruntime` (CPU). Runs the
  cosine comparison against the canonical reference sheet. *License note:* InsightFace's model zoo
  is released for research/non-commercial use; if the studio is ever used commercially, swap in a
  licensed embedding model (e.g. a licensed ArcFace variant) — the `FaceEmbedder` protocol makes
  this a one-file change.
- **Upscaler:** Real-ESRGAN (`realesrgan-x4plus`) for post-render detail; optional, off by default.
- **Safety / NSFW filter:** a local classifier (`models/safety/nsfw_classifier`) applied to every
  render **before** labelling; a fail rejects the item with an audit row (H5). ComfyUI's built-in
  safety checker is also enabled for the SDXL path.

---

## 7. Service topology, ports, startup order

```
┌──────────────────────────── THIS MACHINE (offline inference) ────────────────────────────┐
│                                                                                          │
│  llama.cpp server   127.0.0.1:18434   text (OpenAI-compatible /v1)                        │
│  ComfyUI            127.0.0.1:8188    image (/prompt)                                     │
│  InsightFace        in-process (onnxruntime, CPU)                                         │
│  Studio backend     127.0.0.1:8000    FastAPI (persona/content/approval/audit)             │
│  Studio worker      in-process        local queue (generation/scoring/labelling)          │
│  Dashboard          127.0.0.1:5173    React/Vite dev server                                │
│                                                                                          │
│  SQLite             data/studio.db    content + hash-chained AuditLog                     │
└──────────────────────────────────────────────────────────────────────────────────────────┘
        │  the ONLY outbound path: Instagram Graph API, post-approval, dry-run by default
        ▼
```

**Startup order (RUNBOOK section 2):**

1. `bash scripts/check_env.sh` — must exit 0.
2. Start the llama.cpp server (Hermes local runtime) — `127.0.0.1:18434`.
3. Start ComfyUI headless — `127.0.0.1:8188`.
4. `make -C backend dev` (FastAPI + worker) — `127.0.0.1:8000`.
5. `make -C frontend dev` — `127.0.0.1:5173`.
6. (Optional, deliberate) enable live Graph API tokens per persona.

**Dependency graph:** `Dashboard → Backend → {llama.cpp, ComfyUI, InsightFace} → SQLite`;
`Backend → Graph API client` (only after approval). No service depends on a cloud model.

---

## 8. Egress-block test (offline proof)

`scripts/egress_block_test.py` (task `t_a2ada28c`) runs a **full generation** — text → image →
score → label → draft — with outbound network denied, and asserts **zero external requests**.

Method (no admin required):

1. Start a local **sinkhole** DNS/hosts mapping for the model hosts (`huggingface.co`,
   `api-inference.huggingface.co`, `graph.instagram.com`, `generativelanguage.googleapis.com`,
   `api.openai.com`, `opentelemetry` collectors) to `127.0.0.1`, where nothing listens.
2. Point the studio at `http://127.0.0.1:18434` / `http://127.0.0.1:8188` only.
3. Run the generation pipeline; every HTTP client is constructed with a **local-only** transport
   that raises if the resolved host is not loopback (`backend/app/netguard.py`).
4. Assert: job completes, `ContentItem` has a payload + score + label, and the netguard counter of
   non-loopback connection attempts is **0**.

`backend/tests/test_offline.py` runs the same assertion in CI (netguard active, no network needed).
Guardrail evidence for H1/S1.

---

## 9. Explicit non-negotiables restated

- **No cloud fallback anywhere.** If a local model service is down, the job fails loudly; it never
  retries against a cloud endpoint.
- **No telemetry.** Dependencies are audited in `docs/DEPENDENCY_MAP.md`; the netguard blocks
  egress, so telemetry cannot exfiltrate even if a dependency tried.
- **Model clients bind to loopback.** `TextClient`/`ImageClient` reject any base URL that is not
  `127.0.0.1`/`localhost` (config validation at startup).

Signed: `@wehpet` (task `t_a2ada28c`) · 2026-11-21 · evidence: `scripts/inventory.py` output,
`scripts/check_env.sh`, `scripts/egress_block_test.py`.
