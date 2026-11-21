"""Local image generation client (ComfyUI HTTP API, loopback only).

Implements the two identity modes from docs/LOCAL_STACK.md §4.1:
  - ``fixed_seed``  : base seed + locked descriptor prompt (PRIMARY, zero extra models)
  - ``ip_adapter``  : reference-face conditioned (requires the comfyui-ipadapter-plus
                      custom node — see docs/LOCAL_STACK.md)

Identity drift measured on this rig: fixed_seed alone scores 0.22-0.59 cosine against a
canonical sheet whose own four views are mutually 0.09-0.72 similar, because each view was
drawn independently. IP-Adapter conditioning on one anchor face is what makes the set
self-consistent.
"""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

from ..config import get_settings
from ..netguard import EgressBlocked, sync_client

IPADAPTER_MODEL = "ip-adapter-plus_sdxl_vit-h.safetensors"
CLIP_VISION_MODEL = "CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors"
DEFAULT_IP_WEIGHT = 0.85


class ImageError(RuntimeError):
    pass


class ImageClient:
    def __init__(self, base_url: str | None = None, checkpoint: str | None = None):
        s = get_settings()
        self.base_url = (base_url or s.comfy_base_url).rstrip("/")
        self.checkpoint = checkpoint or "sd_xl_base_1.0.safetensors"
        self.timeout = s.comfy_timeout_s

    # --- workflow -----------------------------------------------------------
    def _workflow(self, prompt: str, negative: str, seed: int, width: int, height: int,
                  reference: dict | None = None, ip_weight: float = DEFAULT_IP_WEIGHT) -> dict:
        wf = {
            "1": {"class_type": "CheckpointLoaderSimple",
                  "inputs": {"ckpt_name": self.checkpoint}},
            "2": {"class_type": "CLIPTextEncode",
                  "inputs": {"text": prompt, "clip": ["1", 1]}},
            "3": {"class_type": "CLIPTextEncode",
                  "inputs": {"text": negative, "clip": ["1", 1]}},
            "4": {"class_type": "EmptyLatentImage",
                  "inputs": {"width": width, "height": height, "batch_size": 1}},
        }
        model_node = ["1", 0]
        if reference is not None:
            wf.update({
                "20": {"class_type": "LoadImage",
                       "inputs": {"image": reference["name"]}},
                "21": {"class_type": "IPAdapterModelLoader",
                       "inputs": {"ipadapter_file": IPADAPTER_MODEL}},
                "22": {"class_type": "CLIPVisionLoader",
                       "inputs": {"clip_name": CLIP_VISION_MODEL}},
                "23": {"class_type": "IPAdapterAdvanced",
                       "inputs": {
                           "model": model_node, "ipadapter": ["21", 0],
                           "image": ["20", 0], "weight": ip_weight,
                           "weight_type": "linear", "combine_embeds": "concat",
                           "start_at": 0.0, "end_at": 1.0,
                           "embeds_scaling": "V only", "clip_vision": ["22", 0]}},
            })
            model_node = ["23", 0]
        wf.update({
            "5": {"class_type": "KSampler",
                  "inputs": {"seed": seed, "steps": 25, "cfg": 7.0,
                             "sampler_name": "dpmpp_2m", "scheduler": "karras",
                             "denoise": 1.0, "model": model_node,
                             "positive": ["2", 0], "negative": ["3", 0],
                             "latent_image": ["4", 0]}},
            "6": {"class_type": "VAEDecode",
                  "inputs": {"samples": ["5", 0], "vae": ["1", 2]}},
            "7": {"class_type": "SaveImage",
                  "inputs": {"filename_prefix": "studio", "images": ["6", 0]}},
        })
        return wf

    def _upload_reference(self, client, path: Path) -> dict:
        with open(path, "rb") as fh:
            files = {"image": (path.name, fh, "image/png")}
            data = {"overwrite": "true", "type": "input"}
            r = client.post(f"{self.base_url}/upload/image", files=files, data=data)
        if r.status_code != 200:
            raise ImageError(f"could not upload reference image: {r.status_code} {r.text[:200]}")
        return r.json()

    def generate(
        self,
        prompt: str,
        negative: str = "",
        *,
        seed: int = 0,
        width: int = 1024,
        height: int = 1024,
        identity_mode: str = "fixed_seed",
        reference_path: str | Path | None = None,
        ip_weight: float = DEFAULT_IP_WEIGHT,
    ) -> bytes:
        if identity_mode not in {"fixed_seed", "ip_adapter"}:
            raise ImageError(f"unknown identity_mode {identity_mode!r}")
        if identity_mode == "ip_adapter" and reference_path is None:
            raise ImageError("identity_mode='ip_adapter' requires reference_path")

        body = {"prompt": self._workflow(prompt, negative, seed, width, height),
                "client_id": str(uuid.uuid4())}
        with sync_client(timeout=self.timeout) as client:
            if identity_mode == "ip_adapter":
                assert reference_path is not None
                ref = self._upload_reference(client, Path(reference_path))
                body["prompt"] = self._workflow(
                    prompt, negative, seed, width, height,
                    reference=ref, ip_weight=ip_weight)
            try:
                r = client.post(f"{self.base_url}/prompt", json=body)
            except EgressBlocked as exc:
                raise ImageError(f"refused non-loopback image endpoint: {exc}") from exc
            if r.status_code != 200:
                raise ImageError(f"ComfyUI returned {r.status_code}: {r.text[:300]}")
            prompt_id = r.json()["prompt_id"]

            images = self._wait_for_output(client, prompt_id)
            if not images:
                raise ImageError("ComfyUI produced no images")
            fname = images[0]
            img = client.get(
                f"{self.base_url}/view",
                params={"filename": fname["filename"],
                        "subfolder": fname.get("subfolder", ""),
                        "type": fname.get("type", "output")},
            )
        if img.status_code != 200:
            raise ImageError(f"could not fetch generated image: {img.status_code}")
        return img.content

    def _wait_for_output(self, client, prompt_id: str, poll_s: float = 1.0) -> list[dict]:
        deadline = time.time() + self.timeout
        while time.time() < deadline:
            h = client.get(f"{self.base_url}/history/{prompt_id}")
            if h.status_code == 200:
                data = h.json()
                if prompt_id in data:
                    entry = data[prompt_id]
                    outputs = entry.get("outputs", {})
                    imgs = []
                    for node in outputs.values():
                        imgs.extend(node.get("images", []))
                    if imgs:
                        return imgs
                    # A failed job never produces output; surface the server's error instead
                    # of sitting out the whole timeout.
                    messages = (entry.get("status") or {}).get("messages", [])
                    for kind, info in messages:
                        if kind == "execution_error":
                            raise ImageError(
                                f"ComfyUI {info.get('node_type')} failed: "
                                f"{str(info.get('exception_message'))[:300]}")
            time.sleep(poll_s)
        raise ImageError(f"ComfyUI job {prompt_id} timed out after {self.timeout}s")

    # --- introspection ------------------------------------------------------
    def object_info(self) -> dict:
        with sync_client(timeout=15) as client:
            r = client.get(f"{self.base_url}/object_info")
        return r.json() if r.status_code == 200 else {}

    def ip_adapter_available(self) -> bool:
        """True when the comfyui-ipadapter-plus node is loaded on the server."""
        try:
            return "IPAdapterAdvanced" in self.object_info()
        except Exception:  # noqa: BLE001 — offline/absent node both mean "no"
            return False

    def queue_depth(self) -> int:
        with sync_client(timeout=10) as client:
            r = client.get(f"{self.base_url}/queue")
        if r.status_code != 200:
            return -1
        data = r.json()
        return len(data.get("queue_pending", [])) + len(data.get("queue_running", []))
