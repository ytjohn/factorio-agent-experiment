# Experiment queue

Living plan. Update status, findings and baselines as experiments run. Each
entry should end with something a later step can rely on: a measured fact, a
script, or a baseline save.

**Target:** agents working in the world while the user joins and watches.
**Constraint:** not every move is an LLM call. Scripted *behaviors* run
until a stop condition, then report back for the next decision.

## Ground rules

- Use the live server freely (no one plays it). Stop/start as needed.
  Note the baseline each experiment starts from; restore it to rerun.
  Use standalone test instances (`mod-source/.../tests/run.py`) for anything
  destructive or for mod regression checks.
- Drive through RCON (`scripts/rcon.py`) from deterministic scripts first.
  Record every call and its observed result in a JSONL transcript
  (`runs/<date>-<experiment>.jsonl`, gitignored unless worth keeping).
- Queued is not done: verify by polling state, never by the return value.
- Prefer driver-side (Python over RCON) logic until a behavior is proven.
  Mod changes require copying the new ZIP to the *client* too, because
  0.1.4 is not on the mod portal and the client can't auto-download it.

## Known facts (2026-11-21)

| Fact | Source |
|---|---|
| No enemies exist: `enemy-base` autoplace size 0, 0 enemy-force entities. Not peaceful mode; expansion and pollution are on | RCON query, tick ~142k |
| 196 chunks charted, chunk x/y −7..6 (~450×450 tiles); coal, iron, copper, stone, uranium present | RCON query |
| 3 agents, all idle; agent_1 inventory empty | `list_agents`, `inspect` |
| Walking charts a 5×5-chunk view every walking tick (`walking.lua` → `chart_view`) | source |
| Pathfinding uses `surface.request_path` with the character's collision mask; paths go around water, cliffs and trees | source, untested on this map |
| Mod's `Spectator` module is disabled; it destroys connected players' characters. Don't enable as-is | source |
| `inspect(true)` returns only position and activity state, not surroundings | RCON |

## Queue

Status: `next`, `queued`, `done`, `parked`.

### Phase 1 — ground truth for one agent

**E1 Observe** — `done` (partly). Agent list, enemy/charting/resource
survey above. Remaining: `get_reachable`, `get_chunks_in_view`,
`get_placement_cues` on agent_1, and a first transcript format.

**E2 Watched walk** — `done` 2026-11-21, user watching. Driver
`scripts/e2_walk.py`, transcript `runs/20261121T205454-e2-walk.jsonl`.
- Walk 30 tiles east on open ground: path ready and moving 8 ticks after the
  request; arrived in 216 ticks (~8 tiles/s); stopped **1.1 tiles short** of
  the goal. Walk home over 14.5 tiles ended 0.15 short. Arrival tolerance
  varies; behaviors must accept "within ~1.5 tiles".
- `stop_walking` while moving: works, stops within one RCON poll (~0.3 tiles).
- `stop_walking` in the *same tick* as `walk_to` (path pending): rejected
  with "Agent is not walking", and the agent then walks the whole route.
  Confirmed handoff risk. Over RCON the path resolved within 2 ticks, so a
  separate call usually lands after it; a same-command cancel does not.
- Unreachable goal (deep water at 61.5, −23.5): `walk_to` returns
  `queued=true`; the agent never moves. The `failed`/`no_path` result only
  goes to the UDP message queue, so **polling can't tell "failed" from
  "pending"**. The driver can only infer failure by timeout (≈3 s here).
- Fix candidates (mod change, needs client ZIP copy): keep a per-agent
  `last_result` per action category that `inspect` returns; make
  `stop_walking` cancel a pending path request. Both are prerequisites for
  E6 stop conditions. **Shipped in mod 0.1.5** (below).

**Mod 0.1.5** — `done` 2026-11-21. `inspect(true)` now returns
`last_results[category]` (latest outcome with `status`, `reason`, `seq`) and
`result_seq`; `stop_walking` cancels pending paths (`cancelled_pending=true`,
result `cancelled`); in-game `/watch <id>`, `/watch off`, `/agents`.
26/26 base and Space Age checks. Live check: same-tick cancel leaves the agent
in place; walking into water reports `failed`/`no_path` 2 ticks after the
request. Baseline before upgrade: `2026-11-21-pre-0.1.5`. (`/agents` run
over RCON writes to the server log, not the RCON reply.)

**E3 Watch tooling** — `done` 2026-11-21. `scripts/watch.py agent_N
[--zoom Z]` sets `player.centered_on` to the agent's character (found by
position; the mod exposes no entity), putting the player in remote view that
follows it; `scripts/watch.py off` calls `exit_remote_view()`. Verified
server-side: camera tracked agent_2 through a 4×20-tile loop; the player's
own character stayed put; return restores the character controller. In-game
`/watch` command is a candidate for the next mod release.

**E4 Terrain and pathfinder limits** — `done` 2026-11-21, user watching.
Scripts `scripts/e4_paths.py` (pathfinder-only probes, teleport reset) and
`scripts/e4_walks.py` (real out-and-back walks). Transcripts
`runs/20261121T210508-e4-paths.jsonl`, `runs/20261121T210554-e4-walks.jsonl`.

Terrain near spawn: no cliffs within ~320 tiles (nearest (−114, −301); 1,164
in the generated area); a small lake at spawn's east; large water west of
x≈−200 and to the south beyond ~y 380; moderate trees, no dense forest.

- 58 probes, 8 directions × 50/100/200/400/550 tiles (+`long_path` variants)
  + 2 beyond the generated edge. Every path in generated land came back in
  **≤40 ticks, mostly ≤5** (polling resolution), even 550 tiles past cliffs.
  Detour ratio 1.0–1.16, worst 1.36 around the spawn lake (E100). Path end
  within ≤1 tile of goal (default goal radius 1).
- All failures were goals in water/on islands or in ungenerated chunks, and
  all reported `failed/no_path` **in the request tick**. No slow failures.
- `pathfind_flags.long_path` made no measurable difference at this scale.
- Real walks (agent_1): E100 lake detour, NW400 through the most trees and
  26 cliffs, E550 to the generated edge; out and back, all `completed`, no
  stalls, end gap ≤1 tile. Effective speed 6.5 tiles/s around the lake,
  ~8 tiles/s otherwise (≈55 s per 400 tiles).
- Walking **charts and generates ahead**: the NW400 and E550 walks charted
  48 and 94 new chunks, and E550 pushed the generated edge out (chunks to
  x≈20+). So the frontier moves with the explorer.

*Implications for E6:* legs don't need to be short for pathfinding's sake.
Split by *observation* needs instead (check discoveries every ~64 tiles =
2 chunks, the chart radius). A leg goal must be on generated land; aim for
the farthest generated land point in the heading, and treat an immediate
`no_path` as "blocked here": rotate the heading ±30°/±60° before reporting
`blocked`. Target in water → `find_non_colliding_position` first.

**E5 Inventory loop** — `queued`. Give measured plates via admin fixture;
mine 2 ore, craft 2 gears, place a chest, put/take. Verify conservation at
each step. *Gives:* the second family of verified actions.

### Phase 2 — scripted behaviors with stop conditions

A behavior is a driver-side routine: `params → runs over many ticks →
report`. The report is what an LLM will see later:

```json
{"behavior": "explore_leg", "params": {...}, "stop_reason": "found_resource",
 "ticks": 1840, "start": {...}, "end": {...},
 "discoveries": [{"kind": "resource", "name": "stone", "position": {...}, "tiles": 120}],
 "errors": []}
```

Stop reasons are always one of a short enum (`completed`, `found_resource`,
`found_enemy`, `blocked`, `path_failed`, `timeout`, `cancelled`, `error`).

**E6 `explore_leg`** — `queued`. Walk direction D for N tiles in legs from
E4, then stop when newly charted chunks contain a resource type or patch
not already known (and, for later, any enemy-force entity). Detect
discoveries by diffing charted chunks before/after each leg and querying
`find_entities_filtered` in the new ones. Handle blocked legs by sidestepping
perpendicular a bounded number of times, then reporting `blocked`.

**E7 Known-world memory** — `queued`. Persist what the driver has learned:
charted bounds, resource patches (merged tiles → patch center, size, rough
amount), blocked directions. Store as a JSON file the next behavior
and later the LLM read. This is what makes "new resource" meaningful.

**E8 Perimeter sweep** — `queued`. Expanding square spiral (east, north,
west, south, each side longer) around base until a radius target or a
stop condition. Built from `explore_leg` + memory. Terrain detours come
from E6's sidestep handling; record which sides closed early.

**E9 Three explorers** — `queued`. One agent per sector, running in parallel,
sharing the memory file. Check independent failures and that discoveries
don't double-report. This is the first "join and watch them work" demo.

### Phase 3 — decisions

**E10 LLM checkpoint loop** — `queued`. An LLM chooses a behavior + params,
gets the report, chooses again. Step budget, readable trace. Starts as a
plain script calling the API; becomes a Spindle tool surface once the
behavior contract settles.

**E11 Gather and build** — `queued`. Bounded production task (e.g. place a
burner drill on coal feeding a chest) as behaviors + checkpoints.

### Parked

**Enemies.** Off now. When relevant: avoidance (keep explore legs outside a
radius of known spawners/worms, from E7 memory) is driver-side and cheap.
Run-and-shoot under attack needs tick-level reaction (`shooting_state`,
retreat pathing through terrain) and belongs in the mod, not the driver.
Revisit only after E9.

**UDP notifications.** Polling is enough for walking/exploring. Add the
listener when latency or RCON load matters, after fixing the failure
notification contract (see handoff risks).

## Log

- 2026-11-21: E1 survey run over RCON; queue written.
- 2026-11-21: E3, mod 0.1.5, E4 done (user watching via /watch).
- 2026-11-21: E2 run with user joined from another machine (needed manual
  mod ZIP copy: Sync can't fetch non-portal mods). Driver helpers in
  `scripts/driver.py`.
