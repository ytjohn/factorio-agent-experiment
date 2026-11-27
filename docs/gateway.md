# Gateway: one service between Factorio and the spindle-agents

Status: built 2026-11-22 (`scripts/gateway.py`, `gateway_core.py`, `gateway_client.py`, `spindle-plugin/`); see E14 in experiments.md.
The design below still holds; "Since the first build" at the end lists what was added and what turned out differently. Reference runtime: **spindle-next** (`~/projects/spindle-next`,
public surface `src/api.ts`, channel plugins per `docs/plugins.md`). The gothmud plugin is the
precedent for the spindle side. See `roadmap.md` for phases and `mod-api-v1.md` for the mod.

## Roles

```
controller (spindle-next process, one per agent dir)
  └─ factorio plugin: channel (websocket to gateway) + pi extension (fac_* tools, fac_wait)
                │  JSON over ws://127.0.0.1:27100, one connection per controller
gateway (Python, one process)
  ├─ RCON: the only connection to the game (Driver, shared, locked)
  ├─ jobs: scripted behaviours, one at a time per body, with stop conditions
  ├─ leases: which controller drives which body
  ├─ events: filters game state into wake / ambient events per controller
  ├─ messages: controller ↔ controller, mirrored to game chat
  └─ state/<world_id>/: world memory, plans, mission claims, leases, job log
Factorio headless server + fv_embodied_agent mod v1
```

The gateway is the only RCON client while it runs, so nothing drives a body behind its back. (`lead.py` never
became a client; it is retired. Operator scripts such as `stock_kit.py` talk RCON directly with the gateway
stopped or idle.)

## Connection and auth

- One websocket per controller. First frame: `{"type":"hello","controller":"lead-a","token":"…","mod_api":"1"}`.
- Tokens are per controller in `~/.config/factorio-agents/<controller>.env`
  (`FAC_GATEWAY_TOKEN`), created by `scripts/new_controller.sh`; the gateway reads the same
  files. Mirrors gothmud's `~/.config/gothmud/<bot>.env`.
- The gateway answers `{"type":"welcome","world_id":…,"tick":…,"bodies":[…leased to you…],"mod_version":…}`
  and refuses if the mod's API version is older than it expects.
- Reconnects (lessons from gothmud `GOTHMUD-RECONNECT.md`): exponential backoff with ±25% jitter,
  unlimited retries, attempt counter reset only after `welcome`, pending calls failed on drop.
  Events queued while a controller is disconnected are kept (bounded) and delivered after
  `welcome`, marked `"late": true`.

## Calls: request → reply by id

Every tool call is one request and exactly one reply with the same id. No capture windows.

```json
→ {"type":"call","id":"c41","tool":"gather","args":{"body":"agent_3","item":"stone","count":25}}
← {"type":"reply","id":"c41","ok":true,"result":{"job_id":"j108","body":"agent_3","state":"running"}}
← {"type":"reply","id":"c42","ok":false,"error":{"code":"not_leased","message":"agent_3 is leased to lead-b"}}
```

- **Instant calls** (reads, `place`, `put`, `research`, `plan_status`, `progress`, …) reply with
  the result.
- **Behaviours** (`goto`, `gather`, `craft`, `smelt`, `build_drill`, `build_plan`, `load_plan`,
  `collect`, `refuel`, `upkeep`, `explore`, …) reply at once with a `job_id`. The outcome
  arrives later as a `job` event. A body runs one job at a time; a new behaviour on a busy body
  is refused unless `"replace": true`, which interrupts the running job.
- Error codes: `not_leased`, `busy`, `bad_args`, `unknown_tool`, `game_error`, `budget`,
  `world_changed`.

## Events: wake and ambient

The gateway never forwards raw game state. Each event has a class:

| Class | Delivered to spindle as | Examples |
|---|---|---|
| `wake` | a user message that starts or follows up a turn | own job `done` / `stuck` / `interrupted`; message addressed to me; lease offered, requested, granted, expired; research finished; mission state changed; body idle with no job for N min |
| `ambient` | `meta.environment` background line, never wakes | other controller's job results; production summary every 5 min; a body of mine blocked (status, not a job end); chat from humans that doesn't mention me |

```json
← {"type":"event","class":"wake","kind":"job","tick":2873001,
   "job":{"id":"j108","body":"agent_3","tool":"gather","state":"done","result":{"stone":25}}}
```

- **Coalescing:** wake events for one controller are batched over `coalesce_ms` (default 3000)
  into one delivery, so ten jobs ending together are one turn. The plugin renders a batch as a
  short list, newest last, each line stamped with game time and body.
- **Always steer:** the plugin delivers every batch as steering. Follow-ups queued during the
  turn that calls `fac_wait` are not delivered by pi's `continue()` after the stop and caused a
  blind-run loop (E14), so they are not used.
- Human chat in Factorio that names a controller (`@lead-a`) is a `wake` message from a human,
  with provenance `human:<player>`.

## Leases

- Every body has at most one holder. Calls naming a body you don't hold fail with `not_leased`.
  Reads (`list_agents`, `world_summary`, `entity_state`) work on any body.
- Initial split comes from the world config (`bodies: {lead-a: [agent_1…agent_5], lead-b: […]}`).
- Calls: `lease_offer{body, to}`, `lease_request{bodies|count, from?, reason}`, `lease_accept{offer_id}`,
  `lease_release{body}`. Each produces `wake` events for the other side.
- **Expiry:** if a controller is disconnected for `lease_ttl` (default 10 min), its bodies'
  jobs finish, then the bodies go to the pool (`holder: null`); any controller may `lease_take`
  a pooled body.
- On a lease change the gateway sets the body's owner tag and, if the new holder asks,
  its label (`set_label`) and colour.

## Messages between controllers

- `message{to, text}` → `wake` event for the recipient (as `steer`), plus a line in Factorio chat
  `[lead-a → lead-b] text` so a watching human sees it. `to: "all"` broadcasts.
- The gateway keeps the last 50 messages per world; `messages{since?}` reads them.
- Coordination that has a structure uses calls, not prose: `claim_mission`, `release_mission`,
  `lease_*`, and plans (ghosts are the shared to-do list; either side can `build_plan`).
- The spindle inbox is not used here: it is polled and doesn't wake the agent.

## Missions and progress

- `progress` evaluates `docs/missions.toml` against the game (what `scripts/progress.py`
  does today) and adds `claimed_by` from `state/<world_id>/claims.json`.
- `claim_mission{id}` fails if another controller holds it; `release_mission{id}`.
- When a mission's state changes (criterion met, mission done, newly unblocked) every
  controller gets a `wake` event.

## Tools (pi extension → gateway)

The pi extension registers each gateway tool as `fac_<tool>` with a TypeBox schema built from
the gateway's `tools` listing at connect, so the tool list lives in one place (Python). It adds
two local tools:

- `fac_wait{for?: "jobs"|"message"|"any", reason?}`: records the wait and calls
  `requestStopAfterTurn` (spindle-next `src/agent/stop-after-turn.ts`), the `mud_wait` pattern.
  The next `wake` event starts the next run. If nothing arrives in `max_wait` (default 15 min),
  the gateway sends a `wake` `idle` event so an agent is never parked forever.
- `fac_stocks` / `fac_fetch` (gateway tools): what is already stored, and collect-before-mine.
- `fac_progress`: shortcut for `progress` with a compact rendering.

Starting tool set: the 22 tools in `scripts/lead.py` plus `progress`, `claim_mission`,
`release_mission`, `lease_*`, `message`, `messages`, `say`, `set_label`, `jobs` (my running
jobs), `cancel_job`.

## Checkpoints and the reviewer

- Every `CHECKPOINT_S` (20 min) the gateway sends each controller a `checkpoint` wake event with
  `factory_report`: rates, active missions and open criteria, stalls, the plant (burner vs
  electric drills, what drills output into), and **manual work** in the window (hand-mining,
  carrying, refuelling, from the job log): the refactoring targets.
- Leads answer with `report` (summary + one next improvement), shown in game chat.
- A **reviewer** controller (`agents/reviewer`, in `world_cfg.reviewers`, default `["reviewer"]`)
  holds no bodies (lease tools refuse it). It wakes on checkpoints, reads `reports`, and
  records `review`: an assessment and at most 3 improvements, each with an owner; owners get
  them as messages, and a summary goes to game chat. Logs: `checkpoints.jsonl`,
  `reports.jsonl`, `reviews.jsonl` in `state/<world_id>/`.
- `checkpoint_now` (operator or reviewer) triggers one immediately.

## Guardrails (from gothmud)

- Output-token cap per turn and loop guards (rate window, repeated identical calls) in the pi
  extension, as `turn-cap.ts` / `loop-guards.ts` do.
- **Spend cap** per controller: the extension tracks cost from usage in `message_end` and,
  over `budget_usd_per_day`, refuses provider requests in `before_provider_request` and tells
  the operator. Spindle has no dollar budget of its own.
- The gateway rate-limits calls per controller (default 5/s) and caps concurrent jobs per body (1).
- Heartbeat: `state/<world_id>/gateway.json` (tick, connected controllers, leases, running
  jobs) for outside monitors; spindle-next's own `state_file` covers the controller side.

## Worlds

- `scripts/new_world.py <world_id> [--seed N] [--bodies N] [--space-age] [--split lead-a:2,lead-b:2]
  [--no-cliffs] [--playbook ANCHOR]`: map generation settings with enemies off (`worlds/<id>/`), new save,
  start server, skip the freeplay intro, spawn bodies via mod v1 `spawn_agent`, write
  `worlds/<id>/world.json` and `state/<world_id>/` (seed, bodies, initial leases). For a playbook world,
  `scripts/playbook_world.py` runs it with the kit and the steam block's block in one go.
- All gateway state lives under `state/<world_id>/`. Nothing assumes coordinates from another
  world; layouts find sites by search (`find_site`, `find_steam_site`).
- If the gateway sees a different map than its `world_id` (seed or save mismatch), every
  call fails with `world_changed` until it is restarted on the right world.

## Controller agent dirs (spindle-next)

```
agents/
  shared/              shared pi extensions (sandbox, guards) for every controller
  lead-a/
    agent.yaml         plugins: [{module: ../../spindle-plugin/plugin.ts}]
                       channels.factorio: {controller: lead-a, gateway_url, coalesce_ms}
    AGENTS.md          role and rules (production facts from lead.py's system prompt)
  lead-b/
spindle-plugin/        plugin.ts, channel/, extension/ (TypeScript, against spindle-next src/api.ts)
```

## Build order

1. Mod v1 fleet verbs (`spawn_agent`, `set_label`, `say`, `get_agent_meta`), then building verbs.
2. Gateway core: websocket server, calls by id, jobs, leases, events, the existing tools moved
   behind it. `lead.py` becomes a client and must reproduce E12/E13 results.
3. `new_world.sh` and a fresh play world.
4. spindle-next plugin: channel, `fac_*` tools from the listing, `fac_wait`, guards, spend cap.
5. One controller on M1, then two.

## Since the first build (to 2026-11-26)

- **Tools:** 86, listed by the gateway at connect (`fac_*` in the plugin). Reads, instant tools and jobs
  (`kind` in the listing). Notable additions: `fac_playbook` (status, next, brief, take), `fac_place_template`,
  `fac_build_plan`, `fac_plan_status`, `fac_check_ports`, `fac_trace_belt`, `fac_check_connections`,
  `fac_place_belt` / `place_underground` / `place_pipe` / `place_pole_line`, `fac_pickup_area`, `fac_report`,
  `fac_review`, `fac_note` and lesson curation.
- **Chains:** any job takes `then: [{tool, args}, ...]` (up to 8 more steps on the same body). Read steps run
  inline and their results go into the chain summary. The lead is woken once: when the chain is done, a step
  fails, or the next step can't start.
- **The kit:** build jobs short of items fetch them from the kit depot's chests and carry on (`MissingItems`,
  up to 6 rounds).
- **Checkpoints:** every 20 min the reviewer gets a factory report (rates, missions, critical checks, stalls,
  connections, manual work, `playbook_ports`) and writes a review; leads get its improvements as messages.
- **Critical checks** (`scripts/critical.py`): power and fuel the factory stops without; open ones come first
  in every lead's right-now line.
- **The right-now line:** before each model call the plugin renders the controller's state (clock, power,
  bodies and idle time, critical items, plans) from `right_now`.
- **Idle and world scans:** a body idle 3 min wakes its lead; every 5 min the gateway scans charted chunks
  and announces new ore patches.
- **Template guard** (`scripts/template_guard.py`): inside a built playbook block, only moves toward the plan
  pass.
- **Missions:** the ladder is chosen per world in `state/<world>/world-config.json` (the playbook world uses
  `docs/missions-playbook.toml`); mission claims are in place but little used.
- **Delivery:** wake events coalesce over 15 s (`coalesce_ms` in each `agent.yaml`), not 3 s.
