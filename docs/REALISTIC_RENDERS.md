# New realistic persona renders

Owner decision: **keep the old renders**. New files are added with a version tag and are never
overwritten or deleted.

## Generated files

| Persona | New render |
|---|---|
| ananya-iyer | `assets/personas/ananya-iyer/generated/ananya-iyer_realistic-v1.png` |
| meera-sharma | `assets/personas/meera-sharma/generated/meera-sharma_realistic-v1.png` |
| zoya-khan | `assets/personas/zoya-khan/generated/zoya-khan_realistic-v1.png` |

Prompts, seeds, model, workflow and output sizes are recorded in
`data/realistic_renders_manifest.json` (gitignored runtime data).

## Why the old renders were replaced in *presentation*, not on disk

The old sample (`zoya-khan_20270852_labeled.png`) was a polished painterly/semi-realistic AI
illustration: oversized eyes, airbrushed skin with no pores, generic archetype and a watermark.
The new renders use a two-pass SDXL workflow at the local ComfyUI endpoint:

1. `CheckpointLoaderSimple` → `sd_xl_base_1.0.safetensors`
2. base `KSampler`: 1024×1024, 32 steps, CFG 6.5, `dpmpp_2m`, `karras`
3. `LatentUpscaleBy`: bicubic 1.5× (1536×1536)
4. detail `KSampler`: 20 steps, CFG 5.0, denoise 0.40
5. `VAEDecode` → `SaveImage`

Prompts are built from the locked identity kit descriptors, wardrobe, palette and camera defaults,
plus the hard photorealism vocabulary in `backend/app/services/photo_realism.py` and a
personality-specific scene. Explicit negatives exclude illustration, doll/plastic skin, lens glare
and watermark/text.

## Regenerate

```bash
PYTHONPATH=. .venv/Scripts/python.exe scripts/generate_realistic_renders.py --tag realistic-v2 --seed-offset 500
```

Use a **new** `--tag` each time: the script refuses to overwrite an existing render. ComfyUI must
be running at `STUDIO_COMFY_BASE_URL` (default `http://127.0.0.1:8188`).

## Known limits

`sd_xl_base_1.0.safetensors` is the only checkpoint installed, and no IP-Adapter, ControlNet or
upscale models are loaded in this ComfyUI instance. Identity therefore comes from locked text
descriptors plus a deterministic seed rather than image-conditioned reference control. A future
photorealism upgrade should install a realistic SDXL fine-tune and an IP-Adapter/ControlNet
pack, then add a new `--tag` generation pass; old files stay intact.
