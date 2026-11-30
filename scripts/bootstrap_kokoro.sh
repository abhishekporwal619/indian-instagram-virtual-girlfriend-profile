#!/usr/bin/env bash
# Create models/kokoro/.venv and install the Kokoro 0.9.4 runtime (CPU torch).
#
# Idempotent: re-running only verifies the venv and the imports. Weights are NOT
# downloaded here — the server fetches hexgrad/Kokoro-82M into models/kokoro/hf on the
# first render, so `bash scripts/studio_ctl.py start kokoro` boots in ~2 s.
#
# IMPORTANT: every pip/python call runs with PYTHONPATH unset. A globally exported
# PYTHONPATH (Hermes exports one pointing at its own venv) makes pip treat that other
# environment's packages as installed and silently skip real dependencies.
set -euo pipefail
cd "$(dirname "$0")/.."

PY="models/kokoro/.venv/Scripts/python.exe"
[ -x "$PY" ] || PY="models/kokoro/.venv/bin/python"

if [ ! -x "$PY" ]; then
  echo "[kokoro] creating models/kokoro/.venv"
  python -m venv models/kokoro/.venv
fi
[ -x "$PY" ] || PY="models/kokoro/.venv/bin/python"

run() { env -u PYTHONPATH "$PY" "$@"; }

echo "[kokoro] installing CPU torch + kokoro deps (skipped when already present)"
run -m pip install -q --upgrade pip
run -m pip install -q --index-url https://download.pytorch.org/whl/cpu torch torchaudio
run -m pip install -q "kokoro==0.9.4" soundfile pyworld numpy

echo "[kokoro] verifying imports"
run - <<'PY'
import numpy, pyworld, soundfile, torch
from kokoro import KPipeline  # noqa: F401
print(f"  torch {torch.__version__}  cuda={torch.cuda.is_available()}  "
      f"numpy {numpy.__version__}  pyworld {pyworld.__version__}")
PY

echo "[kokoro] warming the model cache (config + en/hi voices, ~330 MB on first run)"
run scripts/kokoro_server.py --warm

echo "[kokoro] ready. Start it with: bash scripts/start_studio.sh restart"
echo "        Health check:        curl -s http://127.0.0.1:8002/health"