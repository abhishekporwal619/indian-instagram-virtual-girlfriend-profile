#!/usr/bin/env bash
# One-time local model / node bootstrap (docs/LOCAL_STACK.md section 4.2).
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

echo "[6] Piper TTS runtime + en_US-lessac-medium voice (local reel voiceover)"
PIPER_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/models/piper"
PIPER_ZIP="$(dirname "$PIPER_DIR")/piper_windows_amd64.zip"
PIPER_EXE="$PIPER_DIR/piper.exe"
if [[ -f "$PIPER_EXE" ]] && [[ $(stat -c%s "$PIPER_EXE") -eq 509952 ]]; then
  echo "    runtime present ($(du -sh "$PIPER_DIR" | cut -f1))"
else
  mkdir -p "$PIPER_DIR"
  curl -sL --retry 3 -o "$PIPER_ZIP" \
    https://github.com/rhasspy/piper/releases/download/2023.11.14-2/piper_windows_amd64.zip
  unzip -qo "$PIPER_ZIP" -d "$(dirname "$PIPER_DIR")"
  rm -f "$PIPER_ZIP"
fi
mkdir -p "$PIPER_DIR/voices"
for f in en_US-lessac-medium.onnx en_US-lessac-medium.onnx.json; do
  DEST="$PIPER_DIR/voices/$f"
  if [[ -s "$DEST" ]]; then
    echo "    voice $f present ($(du -h "$DEST" | cut -f1))"
  else
    curl -sL --retry 3 -o "$DEST" \
      "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/$f"
  fi
done

echo
echo "Restart ComfyUI so it loads the new node, then run scripts/check_env.sh."
