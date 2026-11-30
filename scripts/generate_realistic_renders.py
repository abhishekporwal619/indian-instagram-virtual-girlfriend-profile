#!/usr/bin/env python3
"""Generate NEW photorealistic persona renders without touching existing renders.

Old generated files are never removed or overwritten: the output filename carries a tag
(default ``realistic-v1``) and the script refuses to overwrite an existing file.

Uses the local ComfyUI HTTP API only (no cloud services, no private Instagram APIs).
Two-pass SDXL workflow: 1024 base + 1.5x latent upscale + low-denoise detail pass,
dpmpp_2m / Karras, because the base checkpoint alone produced painterly, doll-like faces.
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_PATH = ROOT / "data" / "studio.db"
MANIFEST_PATH = ROOT / "data" / "realistic_renders_manifest.json"

PHOTO_POSITIVE = (
    "photorealistic photograph, genuine candid photo of a real young woman, "
    "shot on a full-frame mirrorless camera, 85mm f/1.8, natural window light, "
    "soft and directional, natural skin texture with visible pores and fine detail, "
    "subsurface scattering, natural skin translucency, real photographic grain, "
    "no digital smoothing, single unique believable human face, individual imperfect "
    "features, asymmetric natural details, not a generic influencer"
)

PHOTO_NEGATIVE = (
    "illustration, painting, drawing, doodle, sketch, cartoon, anime, manga, comic, "
    "vector art, digital art, concept art, 3d render, cgi, octane render, blender render, "
    "doll, porcelain skin, plastic skin, wax figure, uncanny valley, airbrushed, "
    "over-smoothed skin, heavy retouch, composited image, multiple faces, duplicate person, "
    "oversized eyes, doll-like face, perfectly symmetrical face, smooth plastic skin, "
    "text, watermark, signature, logo"
)

SCENES: dict[str, str] = {
    "ananya-iyer": (
        "candid unposed documentary photograph of a clearly South Asian Indian woman architect, "
        "29, warm medium-brown skin, soft oval face, slightly hooded dark-brown eyes looking "
        "directly at the camera mid-sentence, thick black hair in a practical low bun with "
        "loose strands, tiny flat gold stud earrings only, linen shirt with rolled sleeves and "
        "a well-worn work apron, standing at a drawing board with visible architectural plans "
        "and scale rule beside her, natural skin texture, slight facial asymmetry, no retouching"
    ),
    "meera-sharma": (
        "candid snapshot of a clearly South Asian Indian woman writer, 26, light wheatish skin, "
        "round face with soft chin, shoulder-length black hair tucked behind ears, dark brown "
        "curious eyes looking slightly off-camera, a faded old band tee clearly visible under "
        "an open kaftan, canvas tote, small bell-shaped jhumkis, a visible pencil smudge on one "
        "finger, dry slightly smiling lips, cluttered desk with notebooks and pen, unposed "
        "natural imperfection"
    ),
    "zoya-khan": (
        "candid unretouched photograph of a clearly South Asian Indian woman reader, 28 and "
        "young-looking, fair olive skin with warm undertone, long oval face with high "
        "cheekbones, centre-parted loose black hair with several clearly visible grey strands, "
        "hazel-brown calm eyes visible through thin reading glasses with the chain clearly "
        "showing, ivory chikankari kurta and an unmistakable rich emerald green dupatta, "
        "no heavy jewellery, quiet book-lined reading nook, natural skin pores, no lens glare"
    ),
}


def http_json(url: str, payload: dict | None = None, timeout: int = 30) -> dict:
    data = None
    headers = {"Content-Type": "application/json"}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def http_bytes(url: str, timeout: int = 60) -> bytes:
    with urllib.request.urlopen(url, timeout=timeout) as resp:
        return resp.read()


def load_kits() -> dict[str, dict]:
    con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    rows = con.execute(
        """
        SELECT p.slug, k.canonical_refs, k.locked_descriptors, k.wardrobe_tokens,
               k.palette, k.camera_defaults
        FROM identitykit k JOIN persona p ON p.id = k.persona_id
        """
    ).fetchall()
    con.close()
    out: dict[str, dict] = {}
    for row in rows:
        out[row["slug"]] = {
            key: json.loads(row[key] or "null")
            for key in ("canonical_refs", "locked_descriptors", "wardrobe_tokens",
                        "palette", "camera_defaults")
        }
    return out


def flatten(value, prefix: str = "") -> list[str]:
    if isinstance(value, dict):
        result = []
        for k, v in value.items():
            result.extend(flatten(v, f"{prefix}{k} "))
        return result
    if isinstance(value, (list, tuple)):
        result = []
        for item in value:
            result.extend(flatten(item, prefix))
        return result
    text = str(value).replace("_", " ").strip()
    return [f"{prefix}{text}"] if text else []


def build_prompt(slug: str, kit: dict) -> str:
    details = flatten(kit.get("locked_descriptors"))
    wardrobe = flatten(kit.get("wardrobe_tokens"))
    camera = flatten(kit.get("camera_defaults"))
    palette = flatten(kit.get("palette"))
    scene = SCENES.get(slug, "candid natural-light portrait consistent with the locked identity kit")
    parts = [PHOTO_POSITIVE, scene]
    if details:
        parts.append("locked identity: " + ", ".join(details))
    if wardrobe:
        parts.append("wardrobe: " + ", ".join(wardrobe))
    if camera:
        parts.append("camera treatment: " + ", ".join(camera))
    if palette:
        parts.append("colour palette: " + ", ".join(palette))
    return ", ".join(parts)


def workflow(prompt: str, negative: str, seed: int) -> dict:
    return {
        "1": {"class_type": "CheckpointLoaderSimple", "inputs": {"ckpt_name": "sd_xl_base_1.0.safetensors"}},
        "2": {"class_type": "CLIPTextEncode", "inputs": {"text": prompt, "clip": ["1", 1]}},
        "3": {"class_type": "CLIPTextEncode", "inputs": {"text": negative, "clip": ["1", 1]}},
        "4": {"class_type": "EmptyLatentImage",
              "inputs": {"width": 1024, "height": 1024, "batch_size": 1}},
        "5": {"class_type": "KSampler",
              "inputs": {"model": ["1", 0], "seed": seed, "steps": 32, "cfg": 6.5,
                         "sampler_name": "dpmpp_2m", "scheduler": "karras",
                         "positive": ["2", 0], "negative": ["3", 0],
                         "latent_image": ["4", 0], "denoise": 1.0}},
        "6": {"class_type": "LatentUpscaleBy",
              "inputs": {"samples": ["5", 0], "upscale_method": "bicubic", "scale_by": 1.5}},
        "7": {"class_type": "KSampler",
              "inputs": {"model": ["1", 0], "seed": seed + 1, "steps": 20, "cfg": 5.0,
                         "sampler_name": "dpmpp_2m", "scheduler": "karras",
                         "positive": ["2", 0], "negative": ["3", 0],
                         "latent_image": ["6", 0], "denoise": 0.40}},
        "8": {"class_type": "VAEDecode", "inputs": {"samples": ["7", 0], "vae": ["1", 2]}},
        "9": {"class_type": "SaveImage",
              "inputs": {"images": ["8", 0], "filename_prefix": "studio_realistic_detail"}},
    }


def wait_for_image(base_url: str, prompt_id: str, timeout: int) -> bytes:
    deadline = time.time() + timeout
    while time.time() < deadline:
        history = http_json(f"{base_url}/history/{urllib.parse.quote(prompt_id)}", timeout=15)
        entry = history.get(prompt_id)
        if entry:
            images = []
            for node in entry.get("outputs", {}).values():
                images.extend(node.get("images", []))
            if images:
                img = images[0]
                query = urllib.parse.urlencode({
                    "filename": img["filename"],
                    "subfolder": img.get("subfolder", ""),
                    "type": img.get("type", "output"),
                })
                return http_bytes(f"{base_url}/view?{query}", timeout=timeout)
            for kind, info in (entry.get("status") or {}).get("messages", []):
                if kind == "execution_error":
                    raise RuntimeError(
                        f"ComfyUI {info.get('node_type')} failed: "
                        f"{str(info.get('exception_message'))[:300]}"
                    )
        time.sleep(1.0)
    raise TimeoutError(f"ComfyUI job {prompt_id} timed out after {timeout}s")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default="http://127.0.0.1:8188")
    parser.add_argument("--personas", default=",".join(SCENES),
                        help="comma-separated persona slugs (default: all three)")
    parser.add_argument("--tag", default="realistic-v1", help="new filename tag; existing files are never overwritten")
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--seed-offset", type=int, default=0,
                        help="added to the deterministic per-persona seed to explore variations")
    args = parser.parse_args()

    kits = load_kits()
    slugs = [s.strip() for s in args.personas.split(",") if s.strip()]
    unknown = [s for s in slugs if s not in kits]
    if unknown:
        print(f"unknown personas: {unknown}", file=sys.stderr)
        return 2

    manifest = json.loads(MANIFEST_PATH.read_text()) if MANIFEST_PATH.exists() else {"renders": []}
    for slug in slugs:
        prompt = build_prompt(slug, kits[slug])
        seed = 20261130 + sum(ord(c) for c in slug) + args.seed_offset
        client_id = str(uuid.uuid4())
        submitted = http_json(f"{args.base_url}/prompt",
                              {"prompt": workflow(prompt, PHOTO_NEGATIVE, seed),
                               "client_id": client_id}, timeout=30)
        prompt_id = submitted["prompt_id"]
        print(f"[{slug}] submitted {prompt_id} seed={seed}", flush=True)
        image_bytes = wait_for_image(args.base_url, prompt_id, args.timeout)
        out_dir = ROOT / "assets" / "personas" / slug / "generated"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"{slug}_{args.tag}.png"
        if out_path.exists():
            raise FileExistsError(f"refusing to overwrite existing render: {out_path}")
        out_path.write_bytes(image_bytes)
        manifest["renders"].append({
            "persona": slug, "tag": args.tag, "path": str(out_path.relative_to(ROOT)),
            "seed": seed, "prompt_id": prompt_id, "model": "sd_xl_base_1.0.safetensors",
            "workflow": "1024 base + 1.5x latent upscale + 0.40 denoise detail pass",
            "bytes": len(image_bytes),
        })
        MANIFEST_PATH.write_text(json.dumps(manifest, indent=2))
        print(f"[{slug}] wrote {out_path} ({len(image_bytes)} bytes)", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
