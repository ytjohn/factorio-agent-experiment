# factorio-agents

Two lines of work share this repo. Read the one you are asked about; don't start from the code.

| Work | State | Start with |
|---|---|---|
| Training Qwen4 and testing it (Sokoban, spatial, workshop) | current | "Where things stand" in [DEVELOPMENT-HANDOFF.md](DEVELOPMENT-HANDOFF.md), then [training/README.md](training/README.md) and [sokoban-spatial-reasoning-experiment.md](sokoban-spatial-reasoning-experiment.md) |
| Play sessions: leads building the sa-2 base | paused since 2026-11-26 | the rest of DEVELOPMENT-HANDOFF.md |

## Why this exists

The aim is local agents that reason their way through Factorio's multi-step spatial work and coordinate with each
other, not a script that plays the game with LLMs filling in blueprints. The bar: **a local model passes green
science** (workshop W6 and its multi-body variants). So far only Claude Opus passes everything; every local model
fails at or before blue science.

- Training is a means to that, and play sessions will resume. Qwen4-35B-A3B is the default because it balances
  speed and ability and trains on flo; it is not a fixed choice.
- Sokoban is a cheap training ground on trial. If a round of better data doesn't beat the base's own noise, drop it
  and train on Factorio data (the brief, 13a, has the state).
- The process is meant to be written up. Record what was tried, what went wrong and what it taught in
  [docs/lab-notes.md](docs/lab-notes.md) as you go, funny failures included, with a pointer to the evidence.

## This host

The work runs on **flo** (Strix Halo, 120 GB shared by the CPU and GPU), from `~/projects/factorio-agents`. The
repo, the graders' Factorio headless (`~/Downloads/factorio/factorio-headless`), the transcripts, the training and
the llama-server are all here. fran has an older copy of the transcripts and the play-session stack (spindle-next,
bun, the play server's units); nothing for the training loop runs there.

## The loop

```
training/serve.sh status                 # what :8090 serves now
training/serve.sh stop                   # before any training run
training/sft.py ...                      # see training/README.md, "On flo", for the Python it needs
training/serve.sh <run> | base           # serve the new adapter, or the base
OTARI_BASE_URL=http://localhost:8090/v1 .venv/bin/python sokoban/run.py --model <alias> ...
doppler run -p ytnoc -c prd --only-secrets WANB_API_KEY -- uv run training/wandb_evals.py [--push]
training/queue.sh start <name> <file>   # a list of such steps run one after another, detached; status | logs | stop
```

- **One model in memory at a time.** The server holds about 49 GB and a 4k training run about 84 GB. Check
  `training/serve.sh status` and free memory before starting either; never run both.
- **Long jobs outlive the session.** Training takes hours and an evaluation up to 90 minutes: start them detached
  (`systemd-run --user`, or tmux) with a log file, and check on them.
- A model alias used in results needs an entry in `training/models.toml`.
- The local server needs no key. Otari, Anthropic and W&B keys come only from Doppler; never put them in files.
- Graded results (`*/results/*.jsonl`) are committed; transcripts, exports, adapters and `state/` are not in git
  and exist only on this disk.
- Tests: `uv run --with pytest pytest -q tests` (about 12 minutes; it starts Factorio instances).

## Rules

- Don't start a play session, a training run or a model switch without the user's go-ahead: each takes the GPU
  for hours or changes what other runs are measured against.
- The test splits are frozen. Don't tune against them, and don't select Sokoban checkpoints on Factorio results
  (experiment brief, section 9).
- The standing rules in DEVELOPMENT-HANDOFF.md apply to play sessions.
