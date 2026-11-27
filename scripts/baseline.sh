#!/usr/bin/env bash
# Known-good save points for the agents server.
#
#   scripts/baseline.sh list
#   scripts/baseline.sh save NAME "note"   copy the working save into baselines/NAME.zip
#   scripts/baseline.sh restore NAME       back up the working save, then replace it with NAME
#
# The server must be stopped: a running server overwrites the working save on
# autosave and shutdown. Baselines are never loaded directly (a server running
# from a baseline would save over it); restore copies one into place, then
# start the server as usual:
#
#   scripts/baseline.sh restore 2026-11-21-start && systemctl --user start factorio-agent-headless.service
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
# The working save is the play world in data/current-save (as start-server.sh loads it); SAVE= overrides it.
DEFAULT_SAVE="$ROOT/data/saves/freeplay-one-with-agents.zip"
[[ -f "$ROOT/data/current-save" ]] && DEFAULT_SAVE="$(head -1 "$ROOT/data/current-save")"
SAVE="${SAVE:-$DEFAULT_SAVE}"
BASELINES="$ROOT/baselines"
BACKUPS="$ROOT/data/saves/backups"
UNIT=factorio-agent-headless.service

die() { echo "$*" >&2; exit 1; }

require_stopped() {
    if systemctl --user is-active --quiet "$UNIT" 2>/dev/null; then
        die "$UNIT is running; stop it first: systemctl --user stop $UNIT"
    fi
    if pgrep -f -- "--config $ROOT/data/config.ini" >/dev/null; then
        die "A Factorio server is running from $ROOT; stop it first."
    fi
}

valid_name() {
    [[ "$1" =~ ^[A-Za-z0-9._-]+$ ]] || die "Baseline names may contain letters, digits, '.', '_' and '-'."
}

cmd="${1:-list}"
case "$cmd" in
    list)
        shopt -s nullglob
        for f in "$BASELINES"/*.zip; do
            name="$(basename "$f" .zip)"
            note="$(cat "$BASELINES/$name.txt" 2>/dev/null | head -1 || true)"
            printf '%-32s %s\n' "$name" "$note"
        done
        ;;
    save)
        name="${2:-}"; note="${3:-}"
        [[ -n "$name" ]] || die "usage: $0 save NAME \"note\""
        valid_name "$name"
        require_stopped
        [[ -f "$SAVE" ]] || die "Working save not found: $SAVE"
        [[ ! -e "$BASELINES/$name.zip" ]] || die "Baseline $name already exists; choose a new name."
        mkdir -p "$BASELINES"
        cp -p "$SAVE" "$BASELINES/$name.zip"
        {
            echo "${note:-no note}"
            echo "source: ${SAVE#$ROOT/}"
            echo "source mtime: $(date -r "$SAVE" --iso-8601=seconds)"
            echo "sha256: $(sha256sum "$BASELINES/$name.zip" | cut -d' ' -f1)"
        } > "$BASELINES/$name.txt"
        echo "Saved baselines/$name.zip"
        ;;
    restore)
        name="${2:-}"
        [[ -n "$name" ]] || die "usage: $0 restore NAME"
        valid_name "$name"
        require_stopped
        src="$BASELINES/$name.zip"
        [[ -f "$src" ]] || die "No baseline named $name (see: $0 list)"
        if [[ -f "$SAVE" ]]; then
            mkdir -p "$BACKUPS"
            backup="$BACKUPS/$(basename "$SAVE" .zip)-$(date +%Y%m%dT%H%M%S).zip"
            cp -p "$SAVE" "$backup"
            echo "Backed up working save to ${backup#$ROOT/}"
        fi
        cp "$src" "$SAVE"
        echo "Working save now matches baselines/$name.zip"
        ;;
    *)
        die "usage: $0 {list|save NAME \"note\"|restore NAME}"
        ;;
esac
