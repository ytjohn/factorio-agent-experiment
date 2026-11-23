#!/usr/bin/env bash
# One play session: both leads and the reviewer for N minutes (gateway must be running).
#   scripts/run_session.sh 45 [logdir]
# WARN_MIN minutes before the end every controller is told the session is ending, so it writes its
# notes (fac_note) for the next, fresh session. Then the controllers stop.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
MIN="${1:-45}"
LOGDIR="${2:-$ROOT/runs}"
WARN_MIN="${WARN_MIN:-4}"
CONTROLLERS="${CONTROLLERS:-lead-a lead-b reviewer}"
mkdir -p "$LOGDIR"
cd "$ROOT"
stamp="$(date +%Y%m%dT%H%M%S)"
# the session clock in each lead's right-now block (spindle-plugin render.ts renderRightNow)
export FAC_SESSION_MIN="$MIN" FAC_SESSION_END="$(( $(date +%s) + MIN * 60 ))"
pids=()
for n in $CONTROLLERS; do
  timeout "$((MIN * 60))" "$ROOT/scripts/run_controller.sh" "$n" >"$LOGDIR/$stamp-$n.log" 2>&1 &
  pids+=($!)
  sleep 2
done
echo "session $stamp: $CONTROLLERS for $MIN min (logs $LOGDIR/$stamp-*.log)"
sleep "$(((MIN - WARN_MIN) * 60))"
"$ROOT/.venv/bin/python" - "$WARN_MIN" <<'PY'
import sys
sys.path.insert(0, "scripts")
from gateway_client import GatewayClient
print(GatewayClient("operator").call("session_ending", {"minutes": float(sys.argv[1])}))
PY
wait "${pids[@]}" || true
echo "session $stamp ended $(date +%T)"
# which model ran what (from the transcripts); label the session in docs/sessions.toml
"$ROOT/.venv/bin/python" "$ROOT/scripts/model_history.py" --write || true
