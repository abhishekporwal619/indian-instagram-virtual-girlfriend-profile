#!/usr/bin/env bash
# =============================================================================
# start_studio.sh — repeatable, idempotent startup for the local AI studio
#
# Order (docs/RUNBOOK.md section 2): check_env -> LLM -> ComfyUI -> backend -> dashboard.
# Every service binds to 127.0.0.1 only. Ports already in use are left alone.
#
# Usage:
#   bash scripts/start_studio.sh            # start everything, wait for health
#   bash scripts/start_studio.sh status     # report ports / HTTP / pids
#   bash scripts/start_studio.sh stop       # stop services this script started
#   bash scripts/start_studio.sh restart    # stop then start
#   SKIP_ENV_CHECK=1 bash scripts/start_studio.sh   # keep-alive (cheap path)
# =============================================================================
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="$ROOT/.venv/Scripts/python.exe"
CTL="$(cygpath -m "$ROOT/scripts/studio_ctl.py")"   # native C:/... path for Windows Python
ACTION="${1:-start}"

if [[ ! -x "$PY" ]]; then
  echo "[FAIL] missing project venv: $PY" >&2
  exit 1
fi

if [[ "$ACTION" == "start" || "$ACTION" == "restart" ]]; then
  if [[ "${SKIP_ENV_CHECK:-0}" != "1" ]]; then
    echo "==> [1/3] environment gate (scripts/check_env.sh)"
    bash "$ROOT/scripts/check_env.sh" || {
      echo "[FAIL] environment gate failed; nothing started" >&2
      exit 1
    }
  else
    echo "==> [1/3] environment gate skipped (SKIP_ENV_CHECK=1)"
  fi
  echo "==> [2/3] prerequisite paths"
  "$PY" "$CTL" doctor || exit 1
fi

echo "==> [3/3] $ACTION studio stack"
"$PY" "$CTL" "$ACTION" "${@:2}"
RC=$?

if [[ "$ACTION" == "start" || "$ACTION" == "restart" ]]; then
  echo "==> final liveness"
  "$PY" "$CTL" status
fi
exit "$RC"
