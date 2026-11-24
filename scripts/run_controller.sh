#!/usr/bin/env bash
# Run one controller (agents/<name>) under spindle-next with the Anthropic key from doppler.
#   scripts/run_controller.sh lead-a
# PI_CODING_AGENT_DIR points pi at a project-local agent dir with no auth.json, so pi uses
# the keys from doppler (ANTHROPIC_API_KEY, OTARI_FLEET_API_KEY) instead of the operator's global pi login (~/.pi/agent/auth.json).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
NAME="${1:?usage: run_controller.sh <controller>}"
SPINDLE="${SPINDLE_DIR:-$HOME/projects/spindle-next}"
export PI_CODING_AGENT_DIR="$ROOT/agents/.pi-agent"
mkdir -p "$PI_CODING_AGENT_DIR"
# Provider definitions (no secrets: apiKey is "$OTARI_FLEET_API_KEY", expanded by pi)
cp "$ROOT/agents/pi-models.json" "$PI_CODING_AGENT_DIR/models.json"
# pi settings for this project only (never ~/.pi/agent): the compaction summary may use up to 0.8 x
# reserveTokens; at the default 16384 (~13k) GLM's summary with its reasoning hit the cap (session 18)
cp "$ROOT/agents/pi-settings.json" "$PI_CODING_AGENT_DIR/settings.json"
# Fresh session: what it remembers of this world comes from its notes (scripts/wake_seed.py)
"$ROOT/.venv/bin/python" "$ROOT/scripts/wake_seed.py" "$NAME" >/dev/null
exec doppler run -p ytnoc -c prd --only-secrets ANTHROPIC_API_KEY --only-secrets OTARI_FLEET_API_KEY -- \
  "$HOME/.bun/bin/bun" run "$SPINDLE/src/index.ts" run "$ROOT/agents/$NAME"
