#!/usr/bin/env bash
# =============================================================================
# check_env.sh — local-stack environment gate (task t_a2ada28c)
#
# Verifies that a fully-local (no network inference) LLM + image + video stack
# can run on this machine. Reports PASS/FAIL/WARN per component and exits
# non-zero if any HARD requirement is unmet.
#
# Usage (Windows git-bash):   bash scripts/check_env.sh
# Usage (Linux/macOS):        bash scripts/check_env.sh
#
# Exit code: 0 = hard requirements met (warnings allowed), 1 = hard failure.
# =============================================================================
set -u

# ---- thresholds -------------------------------------------------------------
MIN_VRAM_MIB_FREE=1500      # floor for offloaded SDXL (measured working at ~3 GB; ComfyUI offloads)
MIN_DISK_FREE_GB=60         # free disk for models (~30-60 GB)
MIN_RAM_GB=16               # system RAM to stage/offload models
MIN_PY_MAJOR=3
MIN_PY_MINOR=10             # ComfyUI / diffusers want 3.10-3.12
# -----------------------------------------------------------------------------

PASS=0; FAIL=0; WARN=0
ok(){ printf '  [PASS] %s\n' "$1"; PASS=$((PASS+1)); }
ko(){ printf '  [FAIL] %s\n' "$1"; FAIL=$((FAIL+1)); }
wr(){ printf '  [WARN] %s\n' "$1"; WARN=$((WARN+1)); }

echo "====================================================================="
echo " LOCAL STACK ENV CHECK   $(date '+%Y-%m-%d %H:%M:%S %Z')"
echo " project: $(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
echo "====================================================================="

OSNAME="$(uname -s)"
IS_WIN=0
case "$OSNAME" in
  MINGW*|MSYS_NT*|CYGWIN*) IS_WIN=1 ;;
esac

# ---- 1. OS ------------------------------------------------------------------
echo ""
echo "[1] Operating system"
case "$OSNAME" in
  MINGW*|MSYS_NT*|CYGWIN*) ok "Windows (MSYS/git-bash: $OSNAME)" ;;
  Linux)                    ok "Linux" ;;
  Darwin)                   wr "macOS - GPU path uses MPS, not CUDA (re-check VRAM assumptions)" ;;
  *)                        ko "Unrecognized OS: $OSNAME" ;;
esac

# ---- 2. CPU / RAM -----------------------------------------------------------
echo ""
echo "[2] CPU + system RAM"
CPU_MODEL=""; CPU_CORES=""; RAM_GB=""
if [[ $IS_WIN -eq 1 ]]; then
  _ps="$(mktemp -d)/probe.ps1"
  cat > "$_ps" <<'PS'
$c = Get-CimInstance Win32_Processor
Write-Output ("CPU:" + $c.Name.Trim())
Write-Output ("CORES:" + [int]$c.NumberOfLogicalProcessors)
Write-Output ("RAMGB:" + [math]::Round((Get-CimInstance Win32_ComputerSystem).TotalPhysicalMemory/1GB,1))
PS
  _psw="$(cygpath -w "$_ps" 2>/dev/null || echo "$_ps")"
  _out="$(powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$_psw" 2>/dev/null)"; _rc=$?
  rm -f "$_ps"
  CPU_MODEL="$(printf '%s' "$_out" | sed -n 's/^CPU://p')"
  CPU_CORES="$(printf '%s' "$_out" | sed -n 's/^CORES://p')"
  RAM_GB="$(printf '%s' "$_out" | sed -n 's/^RAMGB://p')"
  [[ $_rc -ne 0 || -z "$CPU_MODEL" ]] && wr "Could not read CPU via PowerShell"
elif [[ -r /proc/cpuinfo ]]; then
  CPU_MODEL="$(awk -F: '/model name/{print $2; exit}' /proc/cpuinfo | sed 's/^ *//')"
  CPU_CORES="$(nproc 2>/dev/null)"
  RAM_GB="$(awk '/MemTotal/{printf "%.1f", $2/1024/1024}' /proc/meminfo)"
else
  CPU_MODEL="$(sysctl -n hw.model 2>/dev/null)"; CPU_CORES="$(sysctl -n hw.ncpu 2>/dev/null)"
  RAM_GB="$(sysctl -n hw.memsize 2>/dev/null | awk '{print $1/1073741824}')"
fi
[[ -n "$CPU_MODEL" ]] && ok "CPU: $CPU_MODEL" || ko "CPU model unknown"
[[ -n "$CPU_CORES" && "$CPU_CORES" -ge 4 ]] && ok "Logical cores: $CPU_CORES" || wr "Logical cores: ${CPU_CORES:-?} (want >=4)"
if [[ -n "$RAM_GB" ]] && awk "BEGIN{exit !($RAM_GB >= $MIN_RAM_GB)}"; then
  ok "System RAM: ${RAM_GB} GB (>= ${MIN_RAM_GB})"
else
  ko "System RAM: ${RAM_GB:-?} GB (< ${MIN_RAM_GB})"
fi

# ---- 3. GPU / VRAM ----------------------------------------------------------
echo ""
echo "[3] GPU + VRAM"
HAVE_GPU=0; VRAM_TOTAL_MIB=""; VRAM_FREE_MIB=""; GPU_NAME=""
if command -v nvidia-smi >/dev/null 2>&1; then
  _gpu="$(nvidia-smi --query-gpu=name,memory.total,memory.free --format=csv,noheader 2>/dev/null)"
  if [[ -n "$_gpu" ]]; then
    HAVE_GPU=1
    GPU_NAME="$(printf '%s' "$_gpu" | head -1 | awk -F, '{print $1}' | tr -d ' ')"
    VRAM_TOTAL_MIB="$(printf '%s' "$_gpu" | head -1 | awk -F, '{print $2}' | grep -oE '[0-9]+' | head -1)"
    VRAM_FREE_MIB="$(printf '%s' "$_gpu" | head -1 | awk -F, '{print $3}' | grep -oE '[0-9]+' | head -1)"
    ok "GPU: $GPU_NAME"
    ok "VRAM total: ${VRAM_TOTAL_MIB} MiB, free: ${VRAM_FREE_MIB} MiB"
    _drv="$(nvidia-smi --query-gpu=driver_version --format=csv,noheader 2>/dev/null | head -1)"
    ok "NVIDIA driver: ${_drv:-unknown}"
    _cuda="$(nvidia-smi 2>/dev/null | sed -n 's/.*CUDA Version: *\([0-9.]*\).*/\1/p' | head -1)"
    [[ -n "$_cuda" ]] && ok "CUDA (driver): ${_cuda}"
  fi
fi
if [[ $HAVE_GPU -eq 0 ]]; then
  command -v rocm-smi >/dev/null 2>&1 && wr "AMD GPU (ROCm) - CUDA stack not applicable"
  command -v xpu-smi  >/dev/null 2>&1 && wr "Intel GPU (oneAPI) - CUDA stack not applicable"
  wr "No NVIDIA GPU found via nvidia-smi (CPU-only image path; services may still be healthy)"
fi

# ---- 4. Disk ----------------------------------------------------------------
echo ""
echo "[4] Disk"
if [[ $IS_WIN -eq 1 ]]; then
  _ps2="$(mktemp -d)/disk.ps1"
  cat > "$_ps2" <<'PS'
Get-CimInstance Win32_LogicalDisk -Filter "DriveType=3" | ForEach-Object {
  Write-Output ("DRIVE:" + $_.DeviceID + ":" + [math]::Round($_.FreeSpace/1GB,1))
}
PS
  _ps2w="$(cygpath -w "$_ps2" 2>/dev/null || echo "$_ps2")"
  while IFS= read -r line; do
    d="${line#DRIVE:}"; free="${d##*:}"; dev="${d%%:*}"
    if awk "BEGIN{exit !($free >= $MIN_DISK_FREE_GB)}"; then
      ok "Disk ${free}GB free on ${dev}"
    else
      wr "Disk ${free}GB free on ${dev} (< ${MIN_DISK_FREE_GB}GB)"
    fi
  done < <(powershell.exe -NoProfile -ExecutionPolicy Bypass -File "$_ps2w" 2>/dev/null | grep '^DRIVE:')
  rm -f "$_ps2"
else
  df -BG 2>/dev/null | awk 'NR>1{print $1, $4}' | while read -r dev free; do
    f="${free%G}"; [[ "$f" =~ ^[0-9]+$ ]] || continue
    if [[ "$f" -ge "$MIN_DISK_FREE_GB" ]]; then ok "Disk ${f}GB free on $dev"; else wr "Disk ${f}GB free on $dev (< ${MIN_DISK_FREE_GB}GB)"; fi
  done
fi

# ---- 5. Runtimes ------------------------------------------------------------
echo ""
echo "[5] Runtimes (Python / Node / CUDA)"
PY=""
if [[ -x "./.venv/Scripts/python.exe" ]]; then
  PY="./.venv/Scripts/python.exe"
elif [[ -x "../.venv/Scripts/python.exe" ]]; then
  PY="../.venv/Scripts/python.exe"
else
  for c in python3 python py; do command -v "$c" >/dev/null 2>&1 && { PY="$c"; break; }; done
fi
if [[ -n "$PY" ]]; then
  PVER="$("$PY" --version 2>&1 | awk '{print $2}')"
  PYMAJOR="${PVER%%.*}"; PYMINOR="${PVER#*.}"; PYMINOR="${PYMINOR%%.*}"
  ok "Python: $PVER ($PY)"
  if [[ "$PYMAJOR" -gt $MIN_PY_MAJOR ]] || { [[ "$PYMAJOR" -eq $MIN_PY_MAJOR ]] && [[ "$PYMINOR" -ge $MIN_PY_MINOR ]]; }; then
    :
  else
    ko "Python $PVER < ${MIN_PY_MAJOR}.${MIN_PY_MINOR}"
  fi
  if [[ "$PYMAJOR" -eq 3 && "$PYMINOR" -gt 12 ]]; then
    wr "Python $PVER is newer than 3.12 - pin a 3.10-3.12 venv for ComfyUI/diffusers"
  fi
else
  ko "No python3/python/py on PATH"
fi
command -v node >/dev/null 2>&1 && ok "Node: $(node --version 2>/dev/null)" || wr "Node not found (frontend tooling)"
command -v npm  >/dev/null 2>&1 && ok "npm:  $(npm --version 2>/dev/null)" || wr "npm not found (frontend tooling)"

# ---- 6. Local inference backends --------------------------------------------
echo ""
echo "[6] Local inference backends (localhost-only)"
if command -v ollama >/dev/null 2>&1; then
  ok "Ollama installed: $(ollama --version 2>/dev/null | head -1)"
elif [[ -x "$HOME/AppData/Local/hermes/tools/llamacpp-cuda-12144-win32-x64/llama-server.exe" ]] \
     || ls "$HOME"/AppData/Local/hermes/tools/llamacpp-*/*/llama-server.exe >/dev/null 2>&1 \
     || ls "$HOME"/AppData/Local/hermes/tools/llamacpp-*/llama-server.exe >/dev/null 2>&1; then
  ok "llama.cpp server binary present (hermes/tools)"
else
  wr "No Ollama / llama.cpp binary found (text inference unavailable)"
fi
if ls -d "$HOME"/AppData/Local/Comfy-Desktop >/dev/null 2>&1 || ls -d "$HOME"/ComfyUI >/dev/null 2>&1; then
  ok "ComfyUI install found (Comfy Desktop)"
else
  wr "No ComfyUI install found (image generation unavailable)"
fi
COMFY_ROOT="${COMFY_UI_ROOT:-$HOME/AppData/Local/Comfy-Desktop/ComfyUI-Installs/ComfyUI}"
COMFY_PY="$COMFY_ROOT/standalone-env/python.exe"
if [[ -x "$COMFY_PY" ]] && "$COMFY_PY" -c "import torch, torchvision" >/dev/null 2>&1; then
  ok "ComfyUI python has torch + torchvision ($("$COMFY_PY" -c 'import torch; print(torch.__version__)'))"
else
  ko "ComfyUI python missing torch/torchvision - image generation cannot start"
fi
COMFY_MODELS="${COMFY_UI_ROOT:-$HOME/AppData/Local/Comfy-Desktop/ComfyUI-Installs/ComfyUI}/ComfyUI/models"
if [[ -d "$COMFY_MODELS" ]]; then
  _want_ckpt=6938078334
  if [[ -f "$COMFY_MODELS/checkpoints/sd_xl_base_1.0.safetensors" ]] \
     && [[ $(stat -c%s "$COMFY_MODELS/checkpoints/sd_xl_base_1.0.safetensors") -eq $_want_ckpt ]]; then
    ok "SDXL checkpoint present and complete"
  else
    ko "SDXL checkpoint missing/truncated — run scripts/bootstrap_models.sh"
  fi
  if [[ -d "$COMFY_MODELS/../custom_nodes/ComfyUI_IPAdapter_plus/.git" ]]; then
    ok "comfyui-ipadapter-plus node installed"
    [[ -f "$COMFY_MODELS/ipadapter/ip-adapter-plus_sdxl_vit-h.safetensors" ]] \
      && ok "IP-Adapter Plus weights present" \
      || ko "IP-Adapter weights missing — run scripts/bootstrap_models.sh"
    [[ -f "$COMFY_MODELS/clip_vision/CLIP-ViT-H-14-laion2B-s32B-b79K.safetensors" ]] \
      && ok "CLIP vision (ViT-H/14) present" \
      || ko "CLIP vision model missing — run scripts/bootstrap_models.sh"
  else
    wr "comfyui-ipadapter-plus not installed — identity-conditioned renders unavailable (run bootstrap_models.sh)"
  fi
else
  wr "ComfyUI models dir not found at $COMFY_MODELS"
fi
# Safety classifier (GUARDRAILS H5) — a missing filter fails CLOSED, so treat it as a hard gate.
SAFETY_MODEL="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)/models/nsfw/model_int8.onnx"
if [[ -f "$SAFETY_MODEL" ]] && [[ $(stat -c%s "$SAFETY_MODEL") -eq 87333629 ]]; then
  ok "safety classifier present ($(du -h "$SAFETY_MODEL" | cut -f1))"
else
  ko "safety classifier missing/truncated — run scripts/bootstrap_models.sh (generation will be blocked)"
fi
# Local model service endpoints (started separately; WARN if down)
SERVICES_UP=0
for spec in "llm:127.0.0.1:18435" "hermes-llm:127.0.0.1:18434" "image:127.0.0.1:8188"; do
  name="${spec%%:*}"; addr="${spec#*:}"; host="${addr%:*}"; port="${addr##*:}"
  if command -v curl >/dev/null 2>&1; then
    code="$(curl -s --max-time 3 -o "${TMPDIR:-/tmp}/studio_probe.out" -w '%{http_code}' "http://${host}:${port}/" 2>/dev/null || true)"
    [[ -z "$code" ]] && code="000"
    if [[ "$code" != "000" && "$code" != "401" && "$code" != "404" ]]; then
      ok "${name} service responding on ${host}:${port} (HTTP ${code})"
      SERVICES_UP=$((SERVICES_UP+1))
    elif [[ "$code" == "401" || "$code" == "404" ]]; then
      ok "${name} service responding on ${host}:${port} (HTTP ${code} — up, auth/route expected)"
      SERVICES_UP=$((SERVICES_UP+1))
    else
      wr "${name} service not responding on ${host}:${port} (start it before generation)"
    fi
  fi
done

# ---- 7. VRAM budget ---------------------------------------------------------
echo ""
echo "[7] VRAM budget (diffusion; text runs on CPU in this deployment)"
if [[ $HAVE_GPU -eq 1 && -n "$VRAM_FREE_MIB" ]]; then
  # SDXL fp16 ~6.5 GB, but ComfyUI offloads to system RAM when VRAM is tight.
  # The studio's text model is CPU-resident, so the GPU only serves diffusion.
  if   [[ "$VRAM_FREE_MIB" -ge 9000 ]]; then ok "Free VRAM ${VRAM_FREE_MIB}MiB: SDXL fp16 fully on-GPU (fast)"
  elif [[ "$VRAM_FREE_MIB" -ge 6000 ]]; then ok "Free VRAM ${VRAM_FREE_MIB}MiB: SDXL fp16 fits with headroom"
  elif [[ "$VRAM_FREE_MIB" -ge 3000 ]]; then ok "Free VRAM ${VRAM_FREE_MIB}MiB: SDXL runs with offload (slower; close GPU-heavy apps for speed)"
  elif [[ "$VRAM_FREE_MIB" -ge $MIN_VRAM_MIB_FREE ]]; then
    if [[ $SERVICES_UP -gt 0 ]]; then
      wr "Free VRAM ${VRAM_FREE_MIB}MiB: heavy offload (services already healthy; startup allowed, generation slow)"
    else
      ko "Free VRAM ${VRAM_FREE_MIB}MiB: below the offload floor — close desktop GPU apps (Wallpaper Engine / NVIDIA Broadcast / browsers)"
    fi
  else
    if [[ $SERVICES_UP -gt 0 ]]; then
      wr "Free VRAM ${VRAM_FREE_MIB}MiB: below the offload floor (services already healthy; startup allowed, generation blocked)"
    else
      ko "Free VRAM ${VRAM_FREE_MIB}MiB: below the offload floor — close desktop GPU apps (Wallpaper Engine / NVIDIA Broadcast / browsers)"
    fi
  fi
else
  if [[ $SERVICES_UP -gt 0 ]]; then
    wr "Cannot compute VRAM budget (no NVIDIA free-VRAM reading); services already healthy"
  else
    ko "Cannot compute VRAM budget (no NVIDIA free-VRAM reading)"
  fi
fi

# ---- 8. Verdict -------------------------------------------------------------
echo ""
echo "====================================================================="
printf " RESULT: %d PASS / %d FAIL / %d WARN\n" "$PASS" "$FAIL" "$WARN"
echo "====================================================================="
if [[ $FAIL -gt 0 ]]; then
  echo " >> HARD REQUIREMENT(S) UNMET - environment not ready for the local stack."
  exit 1
fi
echo " >> All hard requirements met (warnings above are advisory)."
exit 0
