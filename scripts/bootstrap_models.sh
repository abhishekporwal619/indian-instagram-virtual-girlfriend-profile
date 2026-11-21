#!/usr/bin/env bash
# One-time local model / node bootstrap (docs/LOCAL_STACK.md §4.2).
#
# Model *downloads* are the only network egress this project ever allows; all inference is
# loopback (netguard.py). Safe to re-run: existing files are skipped.
set -euo pipefail

COMFY_ROOT="${COMFY_UI_ROOT:-$HOME/AppData/Local/Comfy-Desktop/ComfyUI-Installs/ComfyUI}"
if [[ ! -d "$COMFY_ROOT" ]]; then
  echo "ERROR: ComfyUI not found at $COMFY_ROOT (set COMFY_UI_ROOT)" >&2
  exit 1
fi
MODELS="$COMFY_ROOT/ComfyUI/models"
NODES="$COMFY_ROOT/ComfyUI/custom_nodes"

echo "[1] SDXL checkpoint"
mkdir -p "$MODELS/checkpoints"
CKPT="$MODELS/checkpoints/sd_xl_base_1.0.safetensors"
if [[ -f "$CKPT" ]] && [[ $(stat -c%s "$CKPT") -eq 6938078334 ]]; then
  echo "    present ($(du -h "$CKPT" | cut -f1))"
else
  curl -sL --retry 3 -o "$CKPT" \
    https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0/resolve/main/sd_xl_base_1.0.safetensors
fi

echo "[2] comfyui-ipadapter-plus custom node"
mkdir -p "$NODES"
if [[ -d "$NODES/ComfyUI_IPAdapter_plus/.git" ]]; then
  echo "    present"
else
  git clone --depth 1 https://github.com/cubiq/ComfyUI_IPAdapter_plus.git \
    "$NODES/ComfyUI_IPAdapter_plus"
fi

echo "[3] IP-Adapter Plus (SDXL) weights"
mkdir -p "$MODELS/ipadapter"
IPA="$MODELS/ipadapter/ip-adapter-plus_sdxl_vit-h.safetensors"
if [[ -f "$IPA" ]] && [[ $(stat -c%s "$IPA") -eq 847517512 ]]; then
  echo "    present ($(du -h "$IPA" | cut -f1))"
else
  curl -sL --retry 3 -o "$IPA" \
    https://huggingface.co/h94/IP-Adapter/resolve/main/sdxl_models/ip-adapter-plus_sdxl_vit-h.safetensors
fi

echo "[4] CLIP vision (ViT-H/14) for the adapter"
mkdir -p "$MODELS/clip_vision"
CLIP="$MODELS/clip_vision/CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors"
if [[ -f "$CLIP" ]] && [[ $(stat -c%s "$CLIP") -eq 2528373448 ]]; then
  echo "    present ($(du -h "$CLIP" | cut -f1))"
else
  curl -sL --retry 3 -o "$CLIP" \
    https://huggingface.co/h94/IP-Adapter/resolve/main/models/image_encoder/model.safetensors
fi

echo "[5] Safety classifier (GUARDRAILS H5) — ONNX export of Falconsai/nsfw_image_detection"
SAFETY_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/models/nsfw"
mkdir -p "$SAFETY_DIR"
SAFETY="$SAFETY_DIR/model_int8.onnx"
if [[ -f "$SAFETY" ]] && [[ $(stat -c%s "$SAFETY") -eq 87333629 ]]; then
  echo "    present ($(du -h "$SAFETY" | cut -f1))"
else
  curl -sL --retry 3 -o "$SAFETY" \
    https://huggingface.co/onnx-community/nsfw_image_detection-ONNX/resolve/main/onnx/model_int8.onnx
fi

echo
echo "Restart ComfyUI so it loads the new node, then run scripts/check_env.sh."
