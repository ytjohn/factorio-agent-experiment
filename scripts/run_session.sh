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
# even body split for the session (leases carry over and drift: session 13 started 4 to 1)
"$ROOT/.venv/bin/python" - "${SPLIT:-lead-a:2,lead-b:2}" <<'PY' || echo "lease reset failed (continuing)"
import sys
sys.path.insert(0, "scripts")
from gateway_client import GatewayClient
split = {k: int(v) for k, v in (p.split(":") for p in sys.argv[1].split(","))}
print("leases:", GatewayClient("operator").call("reset_leases", {"split": split})["leases"])
PY
# the harness this session ran on (commit, uncommitted files, tool and prompt hashes): docs/session-runs.jsonl
"$ROOT/.venv/bin/python" "$ROOT/scripts/session_record.py" start "$stamp" "$MIN" $CONTROLLERS || echo "session record failed (continuing)"
# a brief for this session (BRIEF=file.json: [{"to": "lead-b", "text": "..."}, ...]), sent BEFORE the controllers
# start: the gateway queues it for each and delivers it as they connect, so the brief is in their first messages
# (session 36: sent 45 s in, after the reviewer's first review had already set a lead on something else).
# "all" is expanded to the controllers by name: the gateway's "all" only reaches connected ones.
if [ -n "${BRIEF:-}" ]; then
  "$ROOT/.venv/bin/python" - "$BRIEF" $CONTROLLERS <<'PY' || echo "brief failed (continuing)"
import json, sys
sys.path.insert(0, "scripts")
from gateway_client import GatewayClient
g = GatewayClient("operator")
names = sys.argv[2:]
for m in json.load(open(sys.argv[1])):
    for to in (names if m["to"] == "all" else [m["to"]]):
        print("brief ->", to, g.call("message", {"to": to, "text": m["text"]})["delivered_to"])
PY
fi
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
"$ROOT/.venv/bin/python" "$ROOT/scripts/session_record.py" end "$stamp" || true
# which model ran what (from the transcripts); label the session in docs/sessions.toml
"$ROOT/.venv/bin/python" "$ROOT/scripts/model_history.py" --write || true
