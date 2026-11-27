#!/usr/bin/env bash
# ST-24 owner walkthrough: reproduces the final Phase 2-7 verification pass.
# Run from any directory:  bash docs/verification/owner_walkthrough.sh
# Windows git-bash/MSYS host; no `make` required.
set -u

REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$REPO" || exit 1
PY="$REPO/.venv/Scripts/python.exe"
API="http://127.0.0.1:8000"

run() {
  printf '\n$ %s\n' "$*"
  "$@"
  printf '[exit %s]\n\n' "$?"
}

section() { printf '\n===== %s =====\n' "$1"; }

section '0. Stack status (LLM -> Comfy -> backend -> frontend)'
run bash scripts/start_studio.sh status

section '1. Backend health and env prerequisites'
run curl -s -w '\nHTTP:%{http_code}\n' "$API/api/health"
run bash scripts/check_env.sh

section '2. Backend suite (180 tests)'
run "$PY" -m pytest backend/tests -q

section '3. Frontend tests + production build gate'
run npm --prefix frontend test
run npm --prefix frontend run build

section '4. Egress guard and dry-run publish'
run "$PY" scripts/egress_block_test.py
echo 'Prerequisite: each active persona needs one pending draft and one credential.'
echo 'If a persona reports "no pending draft" or "no credential", the script FAILS by design.'
run "$PY" scripts/dry_run_all.py

section '5. Audit chain and system tab endpoints'
run curl -s "$API/api/audit/verify"
for path in /api/system/health /api/system/settings /api/system/backups '/api/system/logs?lines=2'; do
  printf '\n$ curl -s %s%s\n' "$API" "$path"
  curl -s "$API$path"
  printf '\n'
done

section '6. Browser smoke walk (manual)'
cat <<'NOTE'
Open http://127.0.0.1:5173 and Tab through the Studio sections nav; the focused
control must show a visible 3px ring in both day and night themes. Activate a
tab with Enter and confirm aria-current moves. No credential values are shown.
NOTE
