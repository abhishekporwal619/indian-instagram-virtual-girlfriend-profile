#!/usr/bin/env bash
# =============================================================================
# bootstrap_indicf5.sh — prepare the IndicF5 Hindi voice service
#
# IndicF5 (ai4bharat) is the studio's Hindi engine. It needs three things that the
# app venv deliberately does not carry:
#   1. a python env with torch + the ai4bharat *fork* of f5_tts  (STUDIO_INDICF5_PY)
#   2. the IndicF5 checkpoint            (<home>/weights/indicf5-orig.safetensors)
#   3. the fork's f5_tts package + vocab (<home>/indicf5_repo, <home>/vocab.txt)
#
# The fork is not optional. PyPI f5-tts 1.2.x is incompatible with IndicF5
# checkpoints (EPSS sampler by default, cache=True forward, changed duration logic)
# and renders fluent-sounding babble with a perfectly healthy reference.
#
# Everything is public and local: the weights and the fork are fetched from a
# public mirror of ai4bharat/IndicF5 (the upstream repo is gated), and nothing is
# uploaded. Runtime stays loopback-only.
#
# Usage:
#   bash scripts/bootstrap_indicf5.sh            # check, fetch what is missing
#   bash scripts/bootstrap_indicf5.sh --check    # report only, no downloads
# =============================================================================
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
HOME_DIR="${STUDIO_INDICF5_HOME:-C:/HERMES/chatterbox-spike/f5}"
PY="${STUDIO_INDICF5_PY:-$HOME_DIR/../f5-venv/Scripts/python.exe}"
CHECK_ONLY=0
[[ "${1:-}" == "--check" ]] && CHECK_ONLY=1
MIRROR="${STUDIO_INDICF5_MIRROR:-raajain/IndicF5}"

say() { printf '[indicf5] %s\n' "$*"; }
fail() { printf '[indicf5][FAIL] %s\n' "$*" >&2; }

[[ -f "$PY" ]] || { fail "missing python env: $PY"; say "set STUDIO_INDICF5_PY, or create one with:
  python -m venv \"\$(dirname \"$PY\")/..\" && \"$PY\" -m pip install torch torchaudio f5-tts soundfile numpy"; exit 1; }
say "python: $PY"
say "home:   $HOME_DIR"

if ! "$PY" - <<'PYCODE'
import importlib.util, sys
need = ["torch", "soundfile", "numpy", "safetensors", "transformers"]
missing = [m for m in need if importlib.util.find_spec(m) is None]
print("[indicf5] python deps missing:", ", ".join(missing) if missing else "none")
sys.exit(1 if missing else 0)
PYCODE
then
  fail "install the missing packages into STUDIO_INDICF5_PY (e.g. \"$PY\" -m pip install torch torchaudio)"
  exit 1
fi

if [[ $CHECK_ONLY -eq 0 ]]; then
  say "fetching fork + checkpoint from $MIRROR (skips files already present)"
  "$PY" - "$HOME_DIR" "$MIRROR" <<'PYCODE'
import shutil, sys
from pathlib import Path
from huggingface_hub import hf_hub_download, snapshot_download

home, mirror = Path(sys.argv[1]), sys.argv[2]
home.mkdir(parents=True, exist_ok=True)
cache = home / ".hfcache"

snap = snapshot_download(mirror, allow_patterns=["f5_tts/*", "checkpoints/*", "config.json"],
                         cache_dir=str(cache))
fork = home / "indicf5_repo"
if not (fork / "f5_tts").is_dir():
    shutil.copytree(snap, fork)
    print(f"[indicf5] fork -> {fork}")
else:
    print(f"[indicf5] fork present -> {fork}")

vocab = fork / "checkpoints" / "vocab.txt"
if vocab.is_file() and not (home / "vocab.txt").is_file():
    shutil.copy2(vocab, home / "vocab.txt")
    print(f"[indicf5] vocab -> {home / 'vocab.txt'}")

weights = home / "weights" / "indicf5-orig.safetensors"
if not weights.is_file():
    weights.parent.mkdir(parents=True, exist_ok=True)
    src = hf_hub_download(mirror, "model.safetensors", cache_dir=str(cache))
    shutil.copy2(src, weights)
    print(f"[indicf5] weights -> {weights} ({weights.stat().st_size/1e9:.2f} GB)")
else:
    print(f"[indicf5] weights present -> {weights}")
PYCODE
fi

REF="$ROOT/models/chatterbox/ref/ananya-hi-ref-v2.wav"
RC=0
for pair in "weights:$HOME_DIR/weights/indicf5-orig.safetensors" \
            "fork:$HOME_DIR/indicf5_repo/f5_tts" \
            "vocab:$HOME_DIR/vocab.txt" \
            "reference:$REF"; do
  label="${pair%%:*}"; path="${pair#*:}"
  if [[ -e "$path" ]]; then say "ok   $label  $path"; else fail "missing $label  $path"; RC=1; fi
done

if [[ $RC -eq 0 ]]; then
  say "ready — start it with: bash scripts/start_studio.sh restart"
  say "health: curl -s http://127.0.0.1:8003/health"
fi
exit $RC