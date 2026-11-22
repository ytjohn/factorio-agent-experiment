#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
FACTORIO_HOME="${FACTORIO_HOME:-$HOME/Downloads/factorio/factorio-headless}"
BINARY="$FACTORIO_HOME/bin/x64/factorio"
# data/current-save (written by scripts/new_world.py) names the play world; SAVE= overrides it.
DEFAULT_SAVE="$ROOT/data/saves/freeplay-one-with-agents.zip"
[[ -f "$ROOT/data/current-save" ]] && DEFAULT_SAVE="$(head -1 "$ROOT/data/current-save")"
SAVE="${SAVE:-$DEFAULT_SAVE}"

if [[ ! -x "$BINARY" ]]; then
    echo "Factorio headless not found at $BINARY; set FACTORIO_HOME to its installation directory." >&2
    exit 1
fi
if [[ ! -f "$SAVE" ]]; then
    echo "Save not found: $SAVE" >&2
    exit 1
fi

EXTRA_ARGS=()
if [[ -f "$ROOT/.env" ]]; then
    set -a; . "$ROOT/.env"; set +a
fi
if [[ -n "${RCON_PASSWORD:-}" ]]; then
    # Localhost only. Factorio takes the password only on the command line.
    EXTRA_ARGS+=(--rcon-bind "127.0.0.1:${RCON_PORT:-27015}" --rcon-password "$RCON_PASSWORD")
fi

mkdir -p "$ROOT/data"
cat > "$ROOT/data/config.ini" <<EOF
[path]
read-data=$FACTORIO_HOME/data
write-data=$ROOT/data
EOF

exec "$BINARY" \
    --config "$ROOT/data/config.ini" \
    --mod-directory "$ROOT/data/mods" \
    --server-settings "$ROOT/server-settings.json" \
    --bind 0.0.0.0 \
    --port "${PORT:-34197}" \
    --start-server "$SAVE" \
    --console-log "$ROOT/data/console.log" \
    "${EXTRA_ARGS[@]}" \
    "$@"
