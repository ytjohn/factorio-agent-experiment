#!/usr/bin/env bash
# Switch what flo's llama-server serves: the base model, or the base with one run's LoRA adapter.
# Run it on flo (or: ssh flo projects/factorio-agents/training/serve.sh ...).
#
#   training/serve.sh base                    # the base alone, alias flo-qwen4-q8
#   training/serve.sh qwen4-sok-R             # base + training/runs/qwen4-sok-R, alias flo-qwen4-q8-sok-R
#   training/serve.sh qwen4-8k-think flo-qwen4-q8-sft-8k-think    # the alias given (the model name in the results)
#   training/serve.sh status | stop | logs
#
# One server at a time: starting one stops whatever is listening on the port first, since two copies of the
# model do not fit in memory, and neither does a server next to a training run (stop it before sft.py).
# The server runs as the transient user unit factorio-llama; its log is in the journal (serve.sh logs).
#
# Environment: PORT (8090), MODEL and DRAFT (the Qwen4 Q8_0 GGUF and its MTP draft head; DRAFT= for none),
# BASE_ALIAS (flo-qwen4-q8), CTX (262144), SLOTS (2), LLAMA_BIN, RUNS (extra directory to look for runs in).
set -euo pipefail

HERE="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
UNIT="${UNIT:-factorio-llama}"
PORT="${PORT:-8090}"
LLAMA_BIN="${LLAMA_BIN:-$HOME/.unsloth/llama.cpp/build/bin/llama-server}"
MODEL="${MODEL:-$HOME/models/qwen4/Qwen4-35B-A3B-Q8_0-00001-of-00003.gguf}"
DRAFT="${DRAFT-$HOME/models/qwen4/mtp-Qwen4-35B-A3B-Q8_0.gguf}"
BASE_ALIAS="${BASE_ALIAS:-flo-qwen4-q8}"
CTX="${CTX:-262144}"
SLOTS="${SLOTS:-2}"
RUN_DIRS=("$HERE/runs" ${RUNS:+"$RUNS"} "$HOME/factorio-train/runs")
URL="http://127.0.0.1:$PORT"

listener() {    # pid of whatever listens on the port, or nothing
    ss -ltnpH "sport = :$PORT" 2>/dev/null | grep -o 'pid=[0-9]*' | head -1 | cut -d= -f2 || true
}

status() {
    local pid; pid="$(listener)"
    if [[ -z "$pid" ]]; then echo "nothing is listening on :$PORT"; return 1; fi
    local cmd; cmd="$(tr '\0' ' ' < "/proc/$pid/cmdline")"
    local alias lora
    alias="$(grep -oP -- '--alias \K\S+' <<<"$cmd" || true)"
    lora="$(grep -oP -- '--lora \K\S+' <<<"$cmd" || true)"
    echo "serving on :$PORT  pid $pid  alias ${alias:-?}"
    echo "  model   $(grep -oP -- ' -m \K\S+' <<<"$cmd" || true)"
    echo "  adapter ${lora:-none (base)}"
    if curl -sf -m 5 "$URL/health" >/dev/null; then echo "  health  ok"; else echo "  health  not ready"; fi
}

stop() {
    systemctl --user stop "$UNIT.service" 2>/dev/null || true
    systemctl --user reset-failed "$UNIT.service" 2>/dev/null || true
    local pid; pid="$(listener)"
    if [[ -n "$pid" ]]; then      # a server started by hand, outside the unit
        echo "stopping pid $pid on :$PORT ($(tr '\0' ' ' < "/proc/$pid/cmdline" | grep -oP -- '--alias \K\S+' || echo '?'))"
        kill "$pid"
        for _ in $(seq 60); do [[ -z "$(listener)" ]] && break; sleep 1; done
    fi
    [[ -z "$(listener)" ]] || { echo ":$PORT is still held by pid $(listener)" >&2; exit 1; }
}

start() {
    local run="$1" alias="${2:-}" lora=()
    if [[ "$run" == base ]]; then
        alias="${alias:-$BASE_ALIAS}"
    else
        local d gguf=""
        for d in "${RUN_DIRS[@]}"; do
            gguf="$(ls "$d/$run"/adapter-gguf/*.gguf 2>/dev/null | head -1 || true)"
            [[ -n "$gguf" ]] && break
        done
        if [[ -z "$gguf" ]]; then
            echo "no adapter GGUF for run '$run' (looked for <dir>/$run/adapter-gguf/*.gguf in: ${RUN_DIRS[*]})" >&2
            echo "runs with one:" >&2
            for d in "${RUN_DIRS[@]}"; do ls -d "$d"/*/adapter-gguf 2>/dev/null | sed 's|/adapter-gguf$||; s|^|  |' >&2 || true; done
            exit 1
        fi
        alias="${alias:-$BASE_ALIAS-${run#qwen4-}}"
        lora=(--lora "$gguf")
    fi
    [[ -x "$LLAMA_BIN" ]] || { echo "llama-server not found at $LLAMA_BIN" >&2; exit 1; }
    [[ -f "$MODEL" ]] || { echo "model not found: $MODEL" >&2; exit 1; }
    local draft=()
    [[ -n "$DRAFT" ]] && draft=(--spec-type draft-mtp -md "$DRAFT" -ngld 999)

    stop
    systemd-run --user --quiet --collect --unit "$UNIT" --description "llama-server: $alias" \
        "$LLAMA_BIN" -m "$MODEL" "${draft[@]}" -ngl 999 -c "$CTX" -np "$SLOTS" --jinja \
        --host 0.0.0.0 --port "$PORT" --alias "$alias" "${lora[@]}"
    echo -n "loading $alias "
    for _ in $(seq 180); do
        if curl -sf -m 3 "$URL/health" >/dev/null; then echo " ready"; status; return 0; fi
        systemctl --user is-active --quiet "$UNIT.service" || { echo " failed"; journalctl --user -u "$UNIT" -n 20 --no-pager >&2; exit 1; }
        echo -n .; sleep 2
    done
    echo " not ready after 6 minutes; see: $0 logs" >&2; exit 1
}

case "${1:-status}" in
    status) status ;;
    stop)   stop; echo "stopped" ;;
    logs)   exec journalctl --user -u "$UNIT" -n "${2:-50}" --no-pager ;;
    -h|--help|help) sed -n '2,16p' "$0" | sed 's/^# \{0,1\}//' ;;
    *)      start "$@" ;;
esac
