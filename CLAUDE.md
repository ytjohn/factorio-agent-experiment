# factorio-agents

Two lines of work share this repo. Read the one you are asked about; don't start from the code.

| Work | State | Start with |
|---|---|---|
| Training Qwen4 and testing it (Sokoban, spatial, workshop) | current | "Where things stand" in [DEVELOPMENT-HANDOFF.md](DEVELOPMENT-HANDOFF.md), then [training/README.md](training/README.md) and [sokoban-spatial-reasoning-experiment.md](sokoban-spatial-reasoning-experiment.md) |
| Play sessions: leads building the sa-2 base | paused since 2026-11-26 | the rest of DEVELOPMENT-HANDOFF.md |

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
