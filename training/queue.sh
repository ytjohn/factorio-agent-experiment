#!/usr/bin/env bash
# Run a list of long jobs one after another on flo, detached from any terminal or session.
#
#   training/queue.sh start <name> <file> [--after <unit>[,<unit>...]]
#   training/queue.sh status              # every queue: running or not, and its last log lines
#   training/queue.sh logs <name> [n]
#   training/queue.sh stop <name>
#
# <file> has one shell command a line, run from the repo root in order. Blank lines and lines starting with #
# are skipped. The queue stops at the first command that fails, unless the line starts with "-" (as in make):
# use that for evaluations, where sokoban/run.py and spatial/run.py exit 1 when any attempt had an error.
# Two commands that should run side by side (one for each server slot) go on one line: ( a & b & wait )
#
# --after waits for the named user units to finish first (e.g. a run already going).
# The queue is the user unit fa-queue-<name>; its log is tmp/logs/queue-<name>.log, with a line when each
# command starts and ends. The file is copied when the queue starts, so editing it later changes nothing.
#
# The one-model-at-a-time rule is the queue file's job: put "training/serve.sh stop" before a training line
# and "training/serve.sh <run>" after it.
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
LOGS="$ROOT/tmp/logs"
export PATH="$HOME/.local/bin:$PATH"      # uv and doppler, which a user unit does not have on its PATH
mkdir -p "$LOGS"

stamp() { date '+%Y-%m-%d %H:%M:%S'; }

run() {     # run <name> <copied file> <after>: the body of the unit
    local name="$1" file="$2" after="$3" log="$LOGS/queue-$1.log" n=0 total
    total="$(grep -cvE '^\s*(#|$)' "$file" || true)"
    cd "$ROOT"
    if [[ -n "$after" ]]; then
        echo "$(stamp) waiting for: $after" >> "$log"
        local u
        for u in ${after//,/ }; do
            while systemctl --user is-active --quiet "$u"; do sleep 30; done
        done
    fi
    echo "$(stamp) queue $name: $total commands" >> "$log"
    while IFS= read -r line || [[ -n "$line" ]]; do
        [[ "$line" =~ ^[[:space:]]*(#|$) ]] && continue
        local keep_going=0
        if [[ "$line" == -* ]]; then keep_going=1; line="${line#-}"; fi
        n=$((n + 1))
        echo "$(stamp) [$n/$total] start: $line" >> "$log"
        local t0=$SECONDS rc=0
        bash -c "$line" >> "$log" 2>&1 < /dev/null || rc=$?
        echo "$(stamp) [$n/$total] exit $rc after $(( (SECONDS - t0) / 60 )) min" >> "$log"
        if (( rc != 0 && keep_going == 0 )); then
            echo "$(stamp) queue $name: STOPPED at command $n" >> "$log"
            exit "$rc"
        fi
    done < "$file"
    echo "$(stamp) queue $name: DONE" >> "$log"
}

case "${1:-status}" in
    start)
        name="${2:?name}"; file="${3:?file}"; after=""
        [[ "${4:-}" == --after ]] && after="${5:?units}"
        [[ -f "$file" ]] || { echo "no such file: $file" >&2; exit 1; }
        if systemctl --user is-active --quiet "fa-queue-$name"; then echo "queue $name is already running" >&2; exit 1; fi
        copy="$LOGS/queue-$name.cmds"
        cp "$file" "$copy"
        systemd-run --user --quiet --collect --unit "fa-queue-$name" --working-directory "$ROOT" \
            "$ROOT/training/queue.sh" _run "$name" "$copy" "$after"
        echo "started fa-queue-$name ($(grep -cvE '^\s*(#|$)' "$copy") commands); log: tmp/logs/queue-$name.log"
        ;;
    _run)   run "$2" "$3" "${4:-}" ;;
    status)
        shopt -s nullglob
        for log in "$LOGS"/queue-*.log; do
            name="$(basename "$log" .log)"; name="${name#queue-}"
            if systemctl --user is-active --quiet "fa-queue-$name"; then state=running; else state="not running"; fi
            echo "== $name: $state"
            grep -E '^[0-9-]+ [0-9:]+ (\[|queue|waiting)' "$log" | tail -n 3 | sed 's/^/   /'
        done
        ;;
    logs)   tail -n "${3:-40}" "$LOGS/queue-${2:?name}.log" ;;
    stop)   systemctl --user stop "fa-queue-${2:?name}"; echo "stopped fa-queue-$2 (a command it had started is stopped with it)" ;;
    -h|--help|help) sed -n '2,19p' "$0" | sed 's/^# \{0,1\}//' ;;
    *)      echo "usage: $0 start <name> <file> [--after units] | status | logs <name> | stop <name>" >&2; exit 2 ;;
esac
