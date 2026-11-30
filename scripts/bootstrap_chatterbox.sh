#!/usr/bin/env bash
# =============================================================================
# bootstrap_chatterbox.sh — one-time local install of the expressive voice engine
#
# Creates an isolated venv under models/chatterbox/ and downloads the multilingual
# Chatterbox multilingual checkpoint (t3_mtl23ls_v2, ~3.2 GB) into models/chatterbox/weights.
# Nothing is installed globally and nothing is uploaded.
#
# Usage:  bash scripts/bootstrap_chatterbox.sh
#         bash scripts/bootstrap_chatterbox.sh --weights-only   # resume download only
# =============================================================================
set -euo pipefail

ROOT_MSYS="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
# Native C:/... form for ROOT. Native tools (uv, python -m venv, torch) do not see
# MSYS path translation here, so an MSYS /c/... argument silently becomes C:\c\...
# and the venv lands in a mirror tree that the script's own $PY test never finds.
if ROOT="$(cd "$ROOT_MSYS" && pwd -W 2>/dev/null)"; then :; else ROOT="$ROOT_MSYS"; fi
[[ "$ROOT" == ?:* ]] || ROOT="$ROOT_MSYS"
VENV="$ROOT/models/chatterbox/.venv"
WEIGHTS="$ROOT/models/chatterbox/weights"
HF_HOME_DIR="$ROOT/models/chatterbox/hf"
WEIGHTS_ONLY="${1:-}"

if [[ "$(uname -s)" == MINGW* || "$(uname -s)" == MSYS* ]]; then
  PY="$VENV/Scripts/python.exe"
else
  PY="$VENV/bin/python"
fi

if [[ "$WEIGHTS_ONLY" != "--weights-only" ]]; then
  if [[ ! -x "$PY" ]]; then
    echo "==> [1/3] creating Python 3.11 venv at models/chatterbox/.venv"
    if command -v uv >/dev/null 2>&1; then
      uv venv --python 3.11 "$VENV"
    else
      python -m venv "$VENV"
    fi
  else
    echo "==> [1/3] venv present: $VENV"
  fi

  echo "==> [2/3] CUDA torch 2.6.0 (cu124) + chatterbox-tts 0.1.7"
  # setuptools<81 is a hard requirement, not hygiene: chatterbox imports `perth`,
  # whose perth_net package does `from pkg_resources import resource_filename`.
  # setuptools>=81 dropped pkg_resources, perth swallows the ImportError and sets
  # PerthImplicitWatermarker = None, and ChatterboxMultilingualTTS.__init__ then dies
  # with "TypeError: 'NoneType' object is not callable" only AFTER loading 3.2 GB of
  # weights. Keep the pin.
  if command -v uv >/dev/null 2>&1; then
    uv pip install --python "$PY" torch==2.6.0 torchaudio==2.6.0 \
      --index-url https://download.pytorch.org/whl/cu124
    uv pip install --python "$PY" "chatterbox-tts==0.1.7" "setuptools<81"
  else
    "$PY" -m pip install --upgrade pip
    "$PY" -m pip install torch==2.6.0 torchaudio==2.6.0 \
      --index-url https://download.pytorch.org/whl/cu124
    "$PY" -m pip install "chatterbox-tts==0.1.7" "setuptools<81"
  fi

  # Smoke the imports without loading weights: catches a broken CUDA/torch pairing now.
  "$PY" - <<'PY'
import torch
print(f"torch {torch.__version__} cuda={torch.cuda.is_available()}")
from chatterbox.mtl_tts import ChatterboxMultilingualTTS  # noqa: F401
PY
fi

echo "==> [3/3] multilingual (t3_mtl23ls_v2) weights -> models/chatterbox/weights"
mkdir -p "$WEIGHTS"
HF_HOME="$HF_HOME_DIR" HF_XET_HIGH_PERFORMANCE=1 HF_HUB_DISABLE_SYMLINKS_WARNING=1 \
  HF_HUB_DISABLE_TELEMETRY=1 "$PY" - <<'PY'
import shutil
from pathlib import Path

from huggingface_hub import snapshot_download

REQUIRED = (
    "ve.pt",
    # chatterbox 0.1.7 ChatterboxMultilingualTTS.from_local() hardcodes this exact
    # name; v3 exists in the repo but is not what the loader reads.
    "t3_mtl23ls_v2.safetensors",
    "s3gen.pt",
    "grapheme_mtl_merged_expanded_v1.json",
    "conds.pt",
    "Cangjie5_TC.json",
)
dest = Path("models/chatterbox/weights")
dest.mkdir(parents=True, exist_ok=True)

# Download into the shared HF cache (resumable, reused by the spike and the service),
# then copy the six files the loader needs into a flat directory `from_local` can read.
snap = Path(snapshot_download(repo_id="ResembleAI/chatterbox", allow_patterns=list(REQUIRED)))
for name in REQUIRED:
    target = dest / name
    if not target.is_file():
        shutil.copy2(snap / name, target)
        print(f"  + {name}")

missing = [n for n in REQUIRED if not (dest / n).is_file()]
if missing:
    raise SystemExit(f"weights still missing: {missing}")
print(f"weights ready in {dest.resolve()}")
PY

echo
echo "Done. Restart the studio so the optional voice service starts and"
echo "/api/voice/status picks it up:"
echo "  bash scripts/start_studio.sh restart"
echo "Check it with: curl -s http://127.0.0.1:8001/health"