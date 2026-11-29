# Blender support

Local `.blend` files can be rendered into the studio's **approval queue** as labeled drafts.
Nothing is published, commented or replied to automatically.

## Layout

| Path | Purpose |
| --- | --- |
| `assets/blender/*.blend` | Trusted scene files. Only `.blend` files here are discoverable. |
| `assets/blender/<scene>_preview.png` | Optional thumbnail shown in the Blender tab. |
| `assets/blender/rendered/` | Raw and AI-labeled render output. |
| `backend/app/services/blender.py` | Headless render job: safety → gate → label → draft → queue. |
| `backend/app/api/blender.py` | `/api/blender/status` and `/api/blender/render`. |

## Setup

Blender is auto-detected from `PATH`, common Blender Foundation install folders, the Steam
install, or `STUDIO_BLENDER_BIN`. Check with:

```bash
curl http://127.0.0.1:8000/api/blender/status
```

The scene must save a camera and frame 1. Render settings in the `.blend` are honored; the
renderer writes a PNG labeled as AI-generated before it reaches the dashboard.

## Use

1. Open the **Blender** tab in the dashboard.
2. Pick a scene and a persona, optionally enter a brief, then click **Render draft**.
3. Wait for the job to finish; the image appears in **Approval queue** with status `pending`.
4. Approve or reject it explicitly, exactly like a ComfyUI draft.

API equivalent:

```bash
curl -X POST http://127.0.0.1:8000/api/blender/render \
  -H 'Content-Type: application/json' \
  -d '{"scene":"studio_card","persona_slug":"ananya-iyer","prompt":"A studio card."}'
```

Poll `GET /api/jobs/<job_id>` for the result.

## Guardrails

- Headless local CLI only: no Instagram browsing, scraping or platform automation.
- Every render passes the local NSFW safety filter and the text content gate.
- Unsafe renders and unavailable safety models **fail closed** (no draft is created).
- Output is visibly labeled and carries a sidecar provenance record.
- Renders are created as `draft` + `pending` approval rows only. There is no auto-approve
  flag, no scheduled Blender publishing, and no unattended publish path.
