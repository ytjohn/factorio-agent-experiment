# Roadmap: from scripted experiments to cooperating spindle-agents launching a rocket

## Status, 2026-11-26

The goal is unchanged (agents cooperating to a rocket launch, a human able to watch). The route changed twice:

| Phase (2026-11-22 plan) | What happened |
|---|---|
| P1 Mod v1 | Done: 1.0.0, 41 tests; frozen since. |
| P2 Gateway | Done, and grew: 86 tools, jobs with chains, leases, checkpoints with a reviewer agent, a replay recorder for the web viewer. `lead.py` never became a client; the spindle controllers replaced it. |
| P3 Play world | Done: `sa-1` (Space Age, enemies off). |
| P4/P5 One, then two controllers | Done in sa-1 sessions 1-38: two leads (GLM Flash; later a local Qwen for lead-b) and a Sonnet reviewer. Red science ~18/min, green 4-6/min; free-designed replacement areas piled up with no output. |
| P6 Climb | Replaced (below). |

**Since sa-2 (2026-11-26): the playbook.** The agents build Nilaus's city-block base from a fixed build order,
with Phase 1's materials handed over as a kit; the gateway guards the templates and writes each step's brief
([playbook.md](playbook.md)). The mission ladder is `docs/missions-playbook.toml` (P1a power and plates through
P2 launch). Current state and next steps: [DEVELOPMENT-HANDOFF.md](../DEVELOPMENT-HANDOFF.md).

**Answered since the plan:** the gateway interface is a websocket with a spindle-next channel plugin
(`spindle-plugin/`); controllers default to otari GLM Flash with a per-controller daily spend cap; the operator
writes a brief per session, and the playbook generates the step briefs.

The rest of this file is the 2026-11-22 plan as written.

## Goal

Two or more spindle-agents (pi-based LLM agents) each control a share of a fleet of embodied
Factorio characters, cooperate, and work through the tech tree to a rocket launch, while a
human can join the server and watch.

A controller is not tied to one body. Ten bodies and two controllers might start 5/5, and
bodies move between controllers as the work changes. A body's id is stable (`agent_7`); its
label is not (`logistics-minion-1` today, `outpost-minion-1` after a hand-over).

## Architecture

```
spindle-agent A ─┐                          ┌─ agent_1 … agent_N   (mod v1: bodies)
                 ├── factorio gateway ──────┤
spindle-agent B ─┘   one RCON connection    └─ world: entities, ghosts, statistics
                     jobs · leases · plans
                     world memory · missions
```

**Mod** (see `mod-api-v1.md`): physics of a body. Frozen at v1 for the play world.

**Gateway**: a long-running Python service built from what `scripts/` already has.
- *Jobs.* Each behaviour (`gather`, `build_plan`, `upkeep`, `explore`, …) runs as an async job on
  one body with stop conditions, and reports `done` / `stuck` / `interrupted` with a result.
  Controllers wait on reports instead of polling. This is `lead.py`'s `wait_for_reports`
  generalised, and it keeps "walk west 40 tiles" out of the LLM loop.
- *Leases.* Every body has one controller. Calls from anyone else are refused. Leases are
  handed over explicitly (`release`, `transfer(body, to)`), and expire if a controller goes
  silent, returning the body to a pool. The gateway sets the body's owner tag and label.
- *Shared state.* World memory (`state/world.json`), plans and ghosts (`state/plans.json`),
  and missions (`docs/missions.toml` plus claims). Ghosts in the world are the shared to-do
  list: any body with the items can fill any plan.
- *Interface.* Tools over a local socket, MCP or HTTP, the same 22 tools `lead.py` has plus
  `progress`, `claim_mission`, `lease`, `transfer`, `spawn_body`, `say`. Decided when the
  spindle side is built; `spindle-gothmud` is the precedent for a game extension.
- *Rules kept from the experiments:* missions use agent-made materials only; admin fixtures
  are for labelled tests; enemies stay off.

**Controller** (spindle extension `spindle-factorio`): a thin client of the gateway. Strategy,
which mission to work, which bodies it needs, and talking to the other controller. Messages
between controllers go through spindle (peers); a body can also `say` them in game chat so a
watching human sees the conversation.

## How two controllers cooperate

1. Each reads `progress` and claims missions (`claimed_by` in the mission file, written by the
   gateway). Missions with no unmet `needs` can run in parallel: after M3, M4 (robots),
   M5 (rail) and M6 (science) are independent.
2. Inside a mission, work splits by plan: one controller ghosts a layout, both fill it.
3. A controller short of bodies asks the other; the other transfers a lease. Upkeep (fuel,
   collection) can be one controller's standing duty with a couple of bodies.
4. The gateway is the referee: one RCON owner, so no two jobs drive the same body.

## Phases

| Phase | Work | Done when |
|---|---|---|
| **P1 Mod v1 core** (done: 1.0.0, 41 tests) | Fleet verbs (spawn, label, colour, say, meta), `rotate_entity`, `copy_settings`, blueprints. Tests in the mod suite. | Suite passes; spawn survives save/load; tag `v1.0.0` |
| **P2 Gateway** (built; lead.py not yet a client) | Service with jobs, leases, world memory, plans, `progress`. `lead.py` becomes a client of it. | `lead.py` runs a mission through the gateway with the same results as today |
| **P3 Play world** (done: `sa-1`, 3 bodies) | Fresh or current save, 10 bodies, mod v1.0, separate from the dev server. | A human joins; bodies idle safely; restart from baseline works |
| **P4 One controller, M1** | Single spindle-agent (or `lead.py`) drives M1: self-sustaining red science. | `progress` shows M1 done and stays done for an hour unattended |
| **P5 Two controllers** | Second spindle-agent; leases, claims and hand-overs exercised on M2. | Both controllers finish M2 with at least one lease transfer |
| **P6 Climb** | M3 → M7, mod v1.x releases at mission boundaries (equipment for M4, rail for M5, launch for M7). | `rockets = 1` |

Experiments still run on the dev server alongside every phase, as in `docs/experiments.md`.

## Facts the plan rests on (from the live game, `tech_path.py`)

- 40 of 44 techs on the silo path remain. Packs needed: red 5950, green 5785, blue 3350,
  production 1600, utility 1000. Military science is not on the path.
- A rocket is 100 rocket parts; each part is 10 processing units, 10 low density structures and
  10 rocket fuel: 1000 of each per launch.
- Robots (M4) need blue science: construction-robotics + personal roboport is about
  2080 red, 1915 green, 400 blue from today.
- Trigger techs: `oil-processing` triggers on mining crude oil (pumpjack), the remaining
  early ones were craft-item triggers (now working for agents, mod 0.1.9).
- Today's burner base stalls when left alone: on 2026-11-22 after several unattended hours,
  12 burner drills had no fuel and 5 furnaces were full. M1's "self-sustaining" bar is there
  for that reason.

## Decisions

- **Space Age play world, rocket goal unchanged** (2026-11-22). `sa-1` runs Space Age on Nauvis with
  enemies off; the intermediate goal is still one rocket launch (in Space Age: 29 techs, red/green/blue
  only, 50 rocket parts of 1+1+1). Missions updated from live data.

- **Play world starts fresh and is regenerable** (2026-11-22). Map generation, body spawn and
  gateway state are scripted so a new world can be made at any time; nothing in the gateway or
  missions may assume coordinates from a previous map. World memory and plans are keyed by world.

## Open questions

- Gateway interface: MCP, HTTP, or spindle extension calling Python directly.
- How much of the plan a controller may edit (adding missions, changing criteria) versus
  only claiming and reporting.
- Budget per controller per mission. Controllers default to otari GLM 5.3 Flash (about
  $0.40/hour of play in E14); Claude stays available per agent.yaml. Each controller has a
  hard daily cap (`budget_usd_per_day`, enforced in the plugin).
