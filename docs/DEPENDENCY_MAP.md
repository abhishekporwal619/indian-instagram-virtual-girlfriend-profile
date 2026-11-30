# DEPENDENCY_MAP.md — Dependency Graph, Licenses, Download Sizes (task `t_a2ada28c`)

Project: `indian-instagram-virtual-girlfriend-profile`
Purpose: prove the stack is **local-only, cloud-free, telemetry-free** (GUARDRAILS H1, S1, S2).
Companion: `docs/LOCAL_STACK.md`.

---

## 1. Dependency graph

```
┌── Dashboard (React/Vite, :5173) ───────────────┐
│   react, react-dom, vite, axios                │
└───────────────┬────────────────────────────────┘
                │ HTTP (localhost)
┌───────────────▼────────────────────────────────┐
│ Studio backend (FastAPI, :8000)                │
│   fastapi, uvicorn, sqlmodel, pydantic,        │
│   apscheduler, cryptography, pillow,           │
│   imagehash, jinja2, httpx, requests           │
└───────┬───────────────┬───────────────┬────────┘
        │               │               │
        │ HTTP loopback │ HTTP loopback │ in-process (onnxruntime CPU)
        │               │               │
┌───────▼──────┐ ┌──────▼───────┐ ┌─────▼──────────────┐
│ llama.cpp    │ │ ComfyUI      │ │ InsightFace        │
│ :18434       │ │ :8188        │ │ buffalo_l          │
│ (text)       │ │ (image)      │ │ (face embedding)   │
└──────────────┘ └──────────────┘ └────────────────────┘
        │               │               │
        └───────────────┴───────────────┴──────► model weights on local disk
                                                   (hermes/models, ComfyUI-Shared/models,
                                                    project models/)

Studio backend ──(ONLY outbound path, post-approval, dry-run default)──► Instagram Graph API
```

**No node in this graph is a cloud model service.** The only outbound edge is the Graph API client.

---

## 2. Python dependencies (backend)

| Package | Version (venv) | License | Telemetry? | Role |
|---|---|---|---|---|
| fastapi | 0.133.x | MIT | No | HTTP API |
| uvicorn[standard] | 0.54.x | BSD-3 | No | ASGI server |
| sqlmodel | 0.0.24+ | MIT | No | ORM / SQLite |
| pydantic / pydantic-settings | 2.x | MIT | No | Settings/validation |
| apscheduler | 3.11.x | MIT | No | Draft scheduler (never publishes) |
| cryptography | 45/46.x | Apache-2.0 / BSD | No | Token encryption at rest |
| pillow | 11.x | HPND (MIT-like) | No | Image I/O, label burn-in |
| imagehash | 4.3.x | BSD-2 | No | Perceptual dedupe |
| jinja2 | 3.1.x | BSD-3 | No | Prompt templates |
| httpx | 0.28.x | BSD-3 | No | HTTP client (loopback + Graph API) |
| requests | 2.34.x | Apache-2.0 | No | Graph API fallback |
| onnxruntime | 1.20+ | MIT | No | Face embedding inference |
| insightface | 0.7.x | MIT (code) | No | Face detector/embedding |
| numpy | 2.x | BSD-3 | No | Numeric |
| pytest / pytest-asyncio | 8.x | MIT | No | Tests |

**Telemetry audit.** None of the above phones home. `pip` is the only thing that uses the network,
and only at install time. The studio's own code contains no analytics/telemetry imports; the
netguard (`backend/app/netguard.py`) blocks non-loopback egress at runtime regardless.
`opentelemetry-api` is a transitive dependency of FastAPI 0.165 (API-only; **no exporter, collector,
or OTLP endpoint is configured anywhere**, so it emits nothing). It is listed here for completeness.

---

## 3. Frontend dependencies

| Package | License | Telemetry? | Role |
|---|---|---|---|
| react / react-dom | MIT | No | UI |
| vite | MIT | No | Dev server / build |
| axios | MIT | No | API client |
| (dev) typescript, @vitejs/plugin-react | MIT / MIT | No | Tooling |

No analytics, no Sentry, no crash reporters.

---

## 4. Model weights + licenses

| Model | Provider | License | Size | Local path |
|---|---|---|---|---|
| Qwen3.5-9B-Q4_K_M | Alibaba Qwen | Apache-2.0 | 5.6 GB | `hermes/models/` |
| Huihui-Qwen3.8-27B-abliterated-Q4_K | Qwen (abliterated fine-tune) | Qwen license (see model card) | 16.8 GB | `hermes/models/` |
| gemma-4-26B-A4B-it-QAT-Q4_0 | Google | Gemma Terms | 14.4 GB | `hermes/models/` |
| SDXL base 1.0 | Stability AI | OpenRAIL++ | ~6.5 GB | `ComfyUI-Shared/models/checkpoints/` |
| SDXL VAE | Stability AI | OpenRAIL++ | ~330 MB | `ComfyUI-Shared/models/vae/` |
| RealESRGAN x4plus | Tencent | BSD-3 | ~65 MB | `ComfyUI-Shared/models/upscale_models/` |
| IP-Adapter FaceID Plus v2 | Tencent ARC | Apache-2.0 | ~1.5 GB | `ComfyUI-Shared/models/ipadapter/` |
| InsightFace buffalo_l | InsightFace | Research / non-commercial | ~300 MB | `models/insightface/` |
| NSFW classifier | project-chosen | MIT/Apache | ~100 MB | `models/safety/` |

> **Commercial-use note.** InsightFace's model zoo is research/non-commercial. If the studio is
> used commercially, replace `buffalo_l` with a licensed ArcFace embedding — the `FaceEmbedder`
> protocol isolates this to one module (`backend/app/services/consistency.py`).

---

## 5. Total one-time download

| Bucket | Size |
|---|---|
| Text model (primary, Qwen3.5-9B) | 5.6 GB |
| Image checkpoint (SDXL + VAE) | ~6.8 GB |
| Upscaler | ~65 MB |
| IP-Adapter (optional) | ~1.5 GB |
| InsightFace | ~300 MB |
| Safety classifier | ~100 MB |
| **Total** | **~11–14 GB** |

Free disk required: `MIN_DISK_FREE_GB=60` in `scripts/check_env.sh` (headroom for outputs + DB).

---

## 6. Network egress rules (runtime)

| Destination | Allowed? | When |
|---|---|---|
| `127.0.0.1:18434` (llama.cpp) | Yes | always |
| `127.0.0.1:8188` (ComfyUI) | Yes | image jobs |
| `127.0.0.1:8000` (backend) | Yes | dashboard API |
| `graph.instagram.com` | **Only** post-approval, if `dry_run_only=false` for that persona | publishing |
| Everything else (HF, OpenAI, Google, OTEL, Sentry, etc.) | **Never** | — |

Enforced by `backend/app/netguard.py` (loopback-only HTTP transport) + `scripts/egress_block_test.py`.

---

## 7. Startup order (summary)

`check_env.sh` → llama.cpp (:18434) → ComfyUI (:8188) → backend (:8000) → frontend (:5173) →
optional per-persona live tokens. Full detail: `docs/LOCAL_STACK.md` section 7 and `docs/RUNBOOK.md` section 2.

Signed: `@wehpet` (task `t_a2ada28c`) · 2026-11-21.
