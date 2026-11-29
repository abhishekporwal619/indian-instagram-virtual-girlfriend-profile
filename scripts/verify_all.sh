#!/usr/bin/env bash
# =============================================================================
# verify_all.sh — one command, one report (CTO plan Phase 0, item 5).
#
# Runs every gate that can run unattended on this machine and prints a single
# PASS/FAIL/SKIP report. Exit 0 only if nothing FAILed.
#
#   bash scripts/verify_all.sh            # full run
#   bash scripts/verify_all.sh --fast     # skip the egress proof (slow)
#
# The health probe is SKIP when the stack is not running — that is not a pass.
# =============================================================================
set -uo pipefail

cd "$(dirname "$0")/.." || exit 1
ROOT=$(pwd)
LOG="$ROOT/data/verify_all.log"
mkdir -p "$ROOT/data"
: > "$LOG"

FAST=0
[ "${1:-}" = "--fast" ] && FAST=1

if [ -x ".venv/Scripts/python.exe" ]; then
  PY=".venv/Scripts/python.exe"
elif [ -x ".venv/bin/python" ]; then
  PY=".venv/bin/python"
else
  PY="python"
fi

# Every project-python invocation wins over Hermes' global PYTHONPATH.
export PYTHONPATH="$ROOT"

results=()
fails=0
skips=0

record() { results+=("$1  $2"); }

run_step() { # name, command...
  local name="$1"; shift
  printf '\n=== %s\n' "$name" | tee -a "$LOG"
  if "$@" >>"$LOG" 2>&1; then
    record PASS "$name"
    printf 'PASS  %s\n' "$name"
  else
    record FAIL "$name"
    fails=$((fails + 1))
    printf 'FAIL  %s (last lines below, full log: data/verify_all.log)\n' "$name"
    tail -n 25 "$LOG" | sed 's/^/      /'
  fi
}

skip_step() {
  record SKIP "$1 ($2)"
  skips=$((skips + 1))
  printf 'SKIP  %s — %s\n' "$1" "$2"
}

printf 'verify_all — %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"

run_step "env check" bash scripts/check_env.sh
run_step "pytest" "$PY" -m pytest backend/tests -q
run_step "frontend unit tests" bash -c "cd frontend && npm test --silent"
run_step "frontend build" bash -c "cd frontend && npm run build"
if [ "$FAST" = "1" ]; then
  skip_step "egress proof" "--fast"
else
  run_step "egress proof" "$PY" scripts/egress_block_test.py
fi

# Health probe: only meaningful against a running stack.
HEALTH=$(curl -fsS --max-time 3 http://127.0.0.1:8000/api/health 2>>"$LOG" || true)
if [ -z "$HEALTH" ]; then
  skip_step "health probe" "stack not running on 127.0.0.1:8000"
else
  printf '\n=== health probe\n%s\n' "$HEALTH" >>"$LOG"
  if "$PY" - "$HEALTH" <<'PY' >>"$LOG" 2>&1
import json, sys
h = json.loads(sys.argv[1])
assert h.get("status") in ("ok", "degraded"), h.get("status")
g = h.get("guardrails", {})
assert g.get("unattended_publish") is False, g
assert "always_on" in g, g
print("health:", h.get("status"), "guardrails:", g.get("enabled"), "always_on:", g.get("always_on"))
PY
  then
    record PASS "health probe"
    printf 'PASS  health probe\n'
  else
    record FAIL "health probe"
    fails=$((fails + 1))
    printf 'FAIL  health probe (see data/verify_all.log)\n'
  fi
fi

printf '\n--------------- summary ---------------\n'
for r in "${results[@]}"; do printf '%s\n' "$r"; done
printf '%s\n' '---------------------------------------'
printf '%d passed, %d failed, %d skipped\n' "$(( ${#results[@]} - fails - skips ))" "$fails" "$skips"

[ "$fails" -eq 0 ] || exit 1