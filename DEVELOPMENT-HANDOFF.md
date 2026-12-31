# Factorio agents: development handoff

Updated 2026-12-31 (the section "Where things stand (2026-12-31)"); the play-session sections are as of 2026-11-26,
after sa-2 session 4. Start here when opening a fresh coding session. The project's first
handoff (the mod's rescue and 2.1 port, the dev server, the raw mod API and its test runner) is kept as
[docs/origins.md](docs/origins.md).

## Where things stand (2026-12-31)

**Start with [docs/training-set-design.md](docs/training-set-design.md)**: the draft design for the next training
run, with the order of work. It is awaiting the user's approval; nothing in it has been run.

Since 2026-12-23 (details in `docs/lab-notes.md`, `docs/spatial-tasks.md`, `docs/workshop-tasks.md`):

- **Sokoban is closed as a training ground** (2026-12-25; brief, 13a). Its failures were mostly the answer format.
- **Prompt and harness fixes on the base** took the spatial hard seven from 42/58 to 60/63 and gave the first
  multi-body green science by a local model. Base Qwen4 with kept thinking now stands at W6-2 8/18, W6-3 2/30,
  spatial green-science 2/18. The ladder is finished; what is left are build failures.
- Settings that matter: `--memory keep`, effort low, 16k output cap (48k fills the context in a few turns),
  `--keep-last N` trims old thinking (ends full contexts, did not raise passes). The pacing hint is dropped.
- flo serves the base on :8090 (`training/serve.sh status`). No queue is running. `tmp/wt-old` is a leftover git
  worktree that can be removed.
- Not done: `training/recovery.py` does not recognise the newer cut/held harness messages; 11 runs of Dec 14-15
  are not in W&B.

The section below is the state at the move to flo and is kept for its table and loose ends.

## Where things stood (2026-12-23)

Play sessions stopped after sa-2 session 4 (2026-11-26); everything below this section describes them and is
unchanged. Since then the work has been on whether a small local model can be trained to do the spatial tasks:

| When | What | Where it is written up |
|---|---|---|
| Nov 27 - Dec 11 | Spatial and workshop graders: single tasks, graded from a fresh rebuild, many models | `docs/spatial-tasks.md`, `docs/workshop-tasks.md` |
| Dec 11 - 13 | Export of graded attempts; two Qwen4 LoRA runs on Factorio data. Neither beat the base. Sending each turn's thinking back (`--memory keep`) helped more than either | `training/README.md` |
| Dec 13 - 15 | Sokoban as a training ground for transfer: engine, solver, frozen suites, Gate 1 (base), two adapters (sok-R, sok-B) evaluated | `sokoban-spatial-reasoning-experiment.md`, 13a |
| Dec 15 - 23 | Paused (the user was on another project) | |
| Dec 23 | Moved to flo: repo, graders, training and serving on one host; `training/serve.sh`; this file and `CLAUDE.md` | `training/README.md`, "Where it runs" |

**Sokoban, where it stopped.** Gate 2 is not passed: neither adapter improved on the base on the primary benchmark
(one-shot S2-S6, agent S4-S6), and sok-B collapsed. Gate 3 (Factorio transfer) has not been run. The numbers are
in the brief, 13a. What to try next is undecided.

**Loose ends.**

- flo's llama-server on :8090 is still the one started by hand on Dec 14 with the sok-R adapter. `serve.sh` has
  been tested on a small model only; the first real switch will be its first load of a Qwen4 adapter.
- 11 evaluation runs from Dec 14-15 (the sok-B and sok-R ones among them) are not in W&B yet:
  `training/wandb_evals.py --since 20261214` lists them, `--push` sends them.
- The adapters made before the move are in `~/factorio-train/runs/` on flo, with the packages training needs in
  `~/factorio-train/pylib`. New runs go to `training/runs/`; `serve.sh` looks in both.
- The play-session stack (spindle-next, bun, the server and viewer units) is on fran only. To run a session on
  flo it would have to be installed there; `state/` and `data/saves/` are already copied.

## What this is

LLM "leads" (spindle-next agents) each direct a few embodied Factorio characters ("bodies") through a gateway,
cooperate, and are reviewed by a third agent. A human can join the server and watch, or follow along in the web
viewer.

Since 2026-11-26 the agents build **Nilaus's Nauvis base** from his City Blocks book, block by block, instead of
designing their own factory. The question is whether agents can follow a rigid, proven plan to a rocket
([docs/playbook.md](docs/playbook.md)). The first world, sa-1 (sessions 1-38, own designs), is kept as baseline
`sa-1-after-s38` with harness tag `harness-sa1-s38`.

Longer term: local open-weight models as leads, a model benchmark once the harness holds still
([docs/benchmark.md](docs/benchmark.md)), and a base that runs unattended for long stretches.

## Play sessions: where things stand (2026-11-26)

World **sa-2**: seed 1331634487, Space Age mods on, cliffs and enemies off, 5 bodies. Playbook anchor NN23, the
kit depot in NN42, the steam block in NM48. Four sessions so far (`docs/sessions.toml`):

| Playbook step | Block | State |
|---|---|---|
| nilaus-steam-power | NM48 | running: 30 boilers on belt coal, 60 engines |
| p1-smelting-copper | NN14 | built except 3 poles; 6 of 8 input ports fed; port pair 1 still carries mixed ore and coal |
| p1-smelting-iron-a | NN34 | built; 1 of 8 input ports fed; its belts around (-45,-29.5) are tangled |
| the other 11 Phase 1 steps | | not started |

Copper reached 115 plates/min in session 3 (mission P1a wants 200). The next session should finish both
smelting blocks' feeds: `fac_check_ports <template>` names what is wrong with each port.

## Running it

Everything runs from the repo root. Keys come only from Doppler (`doppler run -p ytnoc -c prd --only-secrets ...`,
inside `scripts/run_controller.sh`); never put them in files.

| Step | Command |
|---|---|
| Game server | `systemctl --user start factorio-agent-headless.service` (loads `data/current-save`; README) |
| Gateway | `.venv/bin/python scripts/gateway.py` (port 27100; restart it after any Python change under `scripts/`) |
| A session | `BRIEF=docs/briefs/<file>.json scripts/run_session.sh 45` (resets leases 2/2, sends the brief first, runs lead-a, lead-b and the reviewer for 45 min, logs in `runs/<stamp>-*.log`) |
| One controller | `scripts/run_controller.sh lead-a` |
| Viewer | `systemctl --user start factorio-agent-viewer` (plain HTTP on the LAN, port 27200; docs/viewer.md) |
| New playbook world | `.venv/bin/python scripts/playbook_world.py WORLD --seed N --anchor BLOCK --kit BLOCK --steam BLOCK [--replace]` (gateway stopped; `--replace` archives the old save and state). Not yet run end to end. |
| Tests | `uv run --with pytest pytest -q tests` (Python, 52) and `cd spindle-plugin && bun test` (30) |

The controllers load prompts and the plugin at start, so prompt and plugin changes take effect next session;
gateway changes take effect when the gateway restarts.

**How sessions have been run:** write a brief (`docs/briefs/`), start the session, check it at 10 minutes (jobs
started per lead, failures, chain use), and report at the end. After each session, record it in
`docs/sessions.toml` (summary, harness commit, cost, judgement, harness issues). `docs/session-runs.jsonl` gets the
harness record automatically from `run_session.sh`.

## Map of the code

| Layer | Where | Notes |
|---|---|---|
| Mod | `mod-source/factorio-embodied/` → `data/mods/fv_embodied_agent_1.0.0.zip` | Bodies as Lua characters; frozen at API v1 ([docs/mod-api-v1.md](docs/mod-api-v1.md)), 41 tests |
| Gateway | `scripts/gateway.py` (websocket), `gateway_core.py` (86 tools, jobs, leases, events, checkpoints) | The only RCON client ([docs/gateway.md](docs/gateway.md)) |
| Behaviours | `actions.py`, `behaviors.py`, `building.py`, `belt_trace.py`, `port_check.py`, `connections.py`, `critical.py` | What a job does in the game |
| Playbook | `playbook.py`, `templates.py`, `template_guard.py`, `plans.py`, `blocks.py`, `kit.py`, `stock_kit.py` | Steps, block templates, the guard, the kit |
| Controllers | `spindle-plugin/` (channel + `fac_*` tools), `agents/{lead-a,lead-b,reviewer}/` | spindle-next at `~/projects/spindle-next` |
| Prompts | `agents/shared/FACTORIO.md`, `agents/*/AGENTS.md`, `agents/shared/LESSONS.md` (curated by the reviewer) | |
| Worlds | `worlds/<id>/` (map settings, tracked), `state/<id>/` (gateway state, logs), `data/saves/` | |
| Records | `docs/sessions.toml`, `docs/session-runs.jsonl`, `docs/model-history.md` (generated), `docs/briefs/` | |
| History | [docs/experiments.md](docs/experiments.md) (E1-E15), [docs/origins.md](docs/origins.md), [docs/review-2026-11-26.md](docs/review-2026-11-26.md) | |

Retired code is in `scripts/archive/`: `lead.py` (the first single-agent lead, replaced by the gateway and the
spindle controllers) and the `e*_*.py` experiment scripts. Scratch files go in `tmp/` (ignored by git), e.g. the
Nilaus book text `tmp/nilaus-city-block-20.txt`.

Baselines: `sa-2-after-s4` (this world after session 4), `sa-1-after-s38`, and the dev-world ones
(`scripts/baseline.sh list`).

## Models

| Controller | Model | Thinking |
|---|---|---|
| lead-a | GLM 5.3 Flash via otari (`or-glm-flash`) | medium (high ran away in sa-2 s4) |
| lead-b | local Qwen Flash-Next on m5cave (`m5cave:flashnext-oq6e`) | medium |
| reviewer | Claude Sonnet 5.5 | low |

Each controller has a daily spend cap (`budget_usd_per_day` in its `agent.yaml`). A session costs about
$0.20-0.70 for lead-a and $0.30 for the reviewer; lead-b is local.

## Standing rules

- Enemies stay off. Admin fixtures (items given by script) only for labelled tests.
- Don't start a session, or intervene in a running one (restart a controller or the gateway, edit state), without
  the user's go-ahead.
- Keys only through Doppler. Don't modify the global `~/.pi/agent`; pi settings for this project are in
  `agents/pi-settings.json` and `agents/pi-models.json`, copied into `agents/.pi-agent/` at start.
- Don't touch the user's other spindle agents (gothmud, homie, janepi, chassybot). No AGENTS.md or CLAUDE.md at a
  spindle project root.
- The viewer stays plain HTTP on the LAN.
- A world must be regenerable from its seed and scripts; nothing may assume another world's coordinates.

## Open issues

- **Chains** (`then: [...]` on any job) were first used in sa-2 s4, by lead-b. Bodies are still idle much of the
  time.
- **Long reasoning**: at thinking `high`, a lead could spend 10 minutes and 49k tokens on one call and call no tool.
  Both leads are on `medium` from session 5; compare turn times.
- **Free-hand feeds** are where the leads go wrong: mixed items on one belt, splitters used as sorters, drills
  under big poles. The port check and pole guidance (sa-2 s4) target these.
- `playbook_world.py` hasn't rebuilt a world yet.
- Test coverage is thin on `gateway_core.py`, `building.py` and `plans.py`.
