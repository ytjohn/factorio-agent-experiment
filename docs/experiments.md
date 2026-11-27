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

**E6 `explore_leg`** — `done` (first version) 2026-11-21, user watching.
`scripts/explore_leg.py AGENT HEADING_DEG [--max D] [--step 64] [--stop-on any|none|name,...]`.
Heading 0 = east, 90 = south. Walks STEP-tile legs; each leg goal is the
nearest dry, generated land to the heading point; on failure tries turns
0, +30, −30, +60, −60 and reports `blocked` if none work. After each leg,
`World.update` scans newly charted chunks. JSON report is the last output
line; the `tried` list shows every heading attempted on a turning leg.
Runs (transcripts `runs/*-explore-agent_*.jsonl`):
- agent_2 north 500: 8 straight legs, `completed`; oil field (5 wells) at
  (2, −585) was found but filtered as small, which exposed the threshold
  bug below.
- agent_3 SE 500: `found_resource`, oil well at (436, 324).
- agent_1 west: `found_resource` coal 573 tiles (−297, 118); then stone 418
  (−340, 45); then with `--stop-on none` 300 more tiles west, recording iron
  1,555 (−493, 10) and coal 370 (−630, 117).
- Blocking: teleported onto an island off the NW coast: every heading
  `no_land`/`no_path` → `blocked` in 17 ticks, no movement. Spawn lake: no
  turns needed; goal snapping + pathfinder route around it (one 48-tile leg
  took 578 ticks). Mainland NW 700: 8 legs to the coast, then turned −60 and
  −30 to follow the shore, then `blocked` at a headland.
- Fixes during the run: crude-oil counts wells, so discoveries for fluids
  count from 1 (solids still need ≥20 tiles); reports carry
  `chunks_scanned`, `ignored_small_patches`, `tried`.
- Known limits: `max` and `distance` are straight-line displacement from
  the start, not path walked. A coast-following leg can drift far from the
  intended heading. Turning picks the first workable angle, not the best.

**E7 Known-world memory** — `done` (minimal) 2026-11-21. `scripts/world.py`
→ `state/world.json` (gitignored): charted chunk set; resource cells
(8×8 tiles) grouped into patches (same resource, ≤2 empty cells apart) with
stable ids, tiles, amount, center, bbox. `python3 scripts/world.py` refreshes
from everything charted and prints patches. Started at 338 charted chunks,
8 patches. Not yet: blocked-direction memory, per-agent attribution,
patch depletion. Not safe for concurrent writers yet (E9 needs a lock or a
single owner).

**Charted vs visible** (user observation, 2026-11-21): the mod's walking
charts a 5×5-chunk view every tick, so the map looks live while an agent
moves, then fogs over behind it. Those chunks stay *charted* forever
(`is_chunk_charted` true) but are not *visible* (`is_chunk_visible` false):
only player characters and radars give live vision; script charting is a
snapshot, like artillery reveal. Options: periodic re-chart around idle
agents (mod change; still drawn fogged), or agents building radars (E11).

**E8 Perimeter sweep** — `parked`. A spiral mostly re-proves pathfinding
(E4). Parallel explorers (E9) cover ground faster and are more useful.

**E9 Three explorers** — `done` 2026-11-21, user watching.
`scripts/explorers.py agent_1:90 agent_2:270 agent_3:0 [--max D] [--stop-on ...]`.
One process, one thread per agent, one shared RCON connection (Driver
lock) and one shared world memory (`SharedWorld`, lock + single save).
Any agent's update may scan chunks another agent charted, so each discovery
is credited to the **nearest still-exploring agent**, which then stops;
discoveries pending for an agent that already stopped pass to the nearest
active one. Each report keeps the single-agent shape; the summary adds
`credits` (patch, credited_to, scanned_by).
- Run 1 (`runs/20261121T212719-explorers.jsonl`): agent_2 stone (credited
  from agent_1's scan), agent_1 stone after 442 tiles, **agent_3 timed out**
  after 92 tiles: caught on a water-tile corner at (440.07, 355.93). The mod
  steers at waypoints with no stuck detection, so it pushed for 36 s.
- Fix (driver side, `explore_leg.walk`): stall = no movement for 2 s while
  walking with a path → stop, back off 3 tiles diagonally (alternating
  sides), re-path; after 2 tries report `stuck` (new stop reason). Repro by
  teleporting to the same start: stuck at exactly the same spot (deterministic),
  1 unstick, completed.
- Run 2 (`runs/20261121T213002-explorers.jsonl`): all three in parallel,
  82 s wall: agent_2 stone 748 (credited from agent_3's scan), agent_1 stone
  258, agent_3 completed 500 tiles; no stalls. Memory: 844 charted chunks,
  18 patches.
- Notes: stone is common, so `stop_on any` stops early; the caller should
  pick `stop_on`. Stuck detection belongs in the mod eventually (tick-level,
  no RCON polling).

### Phase 3 — decisions

**E10 LLM checkpoint loop** — `done` (first run) 2026-11-21. **One mind, many bodies** (user,
2026-11-21): a single LLM session directs several embodied agents rather than
one session per agent. A role such as "expedition lead" sees the world
memory and every agent's latest report and hands out behaviors. Shape:
- Tools take an agent id: `list_agents`, `world_summary` (known patches,
  charted extent, where each agent is), `explore(agent, heading, max,
  stop_on)`, later `gather`, `build`.
- Behaviors start and return immediately (a handle); reports arrive as
  events that wake the session, so one slow agent never blocks decisions for
  the others. The coordinator (`explorers.py` pattern) owns RCON and memory.
- Step budget, readable trace of decisions vs outcomes.
- Starts as a plain script calling the API; becomes a Spindle agent once
  the tool contract settles. Per-body identity (name, colour, in-game chat)
  can stay even with one mind; splitting into several minds by role
  (explorer lead, builder) is a later choice.

First run: `scripts/lead.py` (manual tool loop, Python SDK in `.venv/`,
`claude-opus-5-5`, effort medium, auto prompt caching, server-side refusal
fallback `fallbacks: "default"`). Key from Doppler, injected per run:

```bash
doppler run -p ytnoc -c prd --only-secrets ANTHROPIC_API_KEY -- \
  .venv/bin/python scripts/lead.py --max-explores 6 --max-turns 25 [--mission "..."]
```

Tools: `list_agents`, `world_summary` (patches + charted reach in 8
directions from spawn), `explore` (non-blocking; `note` echoed to game chat
as `[Lead] ...`), `wait_for_reports`, `finish`. Transcript
`runs/20261121T214048-lead.jsonl`.
- Default mission (new iron/copper/coal/oil, uncharted directions, all three
  agents), budget 6 explores: **8 model turns, $0.088**, about 6 minutes.
  Every request after the first read the prompt from cache (≤6.4k tokens).
- Decisions were sensible: read the world first, saw south charted only 294
  tiles out and sent agent_1 there, spread the others to the least-charted
  directions, launched all three in one turn, dropped `coal` from
  agent_2's stop_on after it found a small coal patch, redirected agent_1
  along the shore after water + `stuck`, then finished with an accurate
  summary and a suggestion for next time.
- Found coal 63 tiles (66, −720), copper 36 (28, 324), coal 38 (132, 420).
  No new iron or oil.
- Issue: agent_1's two unstick back-offs at (−309, 313) didn't move it (same
  position both times, at the water's edge), so it reported `stuck`.
  Back-off should check it actually moved and try a different direction.


**E11 Gather and build** — `done` 2026-11-21.
Goal (user): gather coal, build burner drills, put one on each resource
patch. Radar is locked in the tech tree; burner drill, stone furnace, gears,
wooden/iron chest, burner inserter, belts are available.

Facts measured on the live map:
| Item | Recipe | Notes |
|---|---|---|
| burner-mining-drill | 3 iron-plate + 3 iron-gear-wheel + 1 stone-furnace, 2 s | = 9 plates + 5 stone |
| stone-furnace | 5 stone, 0.5 s | |
| iron-gear-wheel | 2 iron-plate, 0.5 s | |
| iron-plate | 1 iron-ore, 3.2 s, **smelting only** | needs a placed, fuelled furnace |
| wooden-chest | 2 wood, 0.5 s | a tree gives 4 wood |
- Hand mining: 2 s per ore (stone/coal/iron: 10 stone = 1,210 ticks); a
  tree ~1 s. Character must stand within **2.7 tiles** (resource reach);
  build distance 10.
- First drill from an empty inventory (agent_1, `scripts/e11_first_drill.py`
  + resume): about 3 min of game time plus walking. Furnace placed at
  (−23, −34) by the iron patch; drill on coal at (−15, −52).
- A burner drill drops output on the ground in front and **blocks after one
  item** (`waiting_for_space_in_destination`). It needs a chest, a
  furnace or another entity at its drop point.

Transfers (`scripts/e11_transfers.py` + follow-ups), all verified by inventory
counts:
| Transfer | Call | Result |
|---|---|---|
| agent → furnace fuel / input | `put_inventory_item(..., "fuel"/"input", ...)` | ok |
| furnace output → agent | `take_inventory_item(..., "output", ...)` | ok (9 plates) |
| agent ↔ drill fuel | put/take `"fuel"` | ok (1 → 0 → 3) |
| ground item → agent | `pickup_entity("item-on-ground", drop_position)` | ok; drill resumes |
| drill → chest | chest placed on the drop point | 8 coal in 30 s (0.25/s) |
| chest → agent | `take_inventory_item(..., "chest", ...)` | ok (8 coal) |
| drill → furnace | furnace placed on the drop point | 7 plates in ~30 s |
- Placing on a drop point: use the entity's **tile footprint**, not its
  collision box (a furnace's box is ±0.7 and misses the drop point by
  0.004). Clear ground items and place **in the same tick**
  (`actions.clear_and_place`); a working drill refills the spot within a
  second, and the mod then silently placed the chest one tile away.
  `actions.place` now rejects any placement the mod moved.
- `drop_target` reads nil even when feeding a furnace; check the target's
  inventory instead.
- Mod 0.1.6: hand-mining trees crashed (2.1 `shared_probability` is a
  `{min,max}` range). Fixed, regression test added (28/28), deployed after
  baseline `2026-11-21-first-drills`.
- Driver fixes: Lua `x--37.8` became a comment (parenthesise negatives);
  Lua errors now raise; inventory is a list of {name, quality, count}.
- Primitives in `scripts/actions.py`: goto_resource, mine, craft, place,
  clear_and_place, put, take, entity_state, free_spot.

Lead behaviors (`scripts/behaviors.py`, tools in `lead.py`): `gather`
(ore/stone/coal, or wood from trees), `craft`, `smelt` (idle furnace or place
one; ~0.075 coal per plate), `build_drill(patch, output=chest|furnace|pair)`,
`collect`, `refuel`; `world_summary` lists structures with status/contents.
- **Drill pair** (user tip): `output: "pair"` on coal places two drills
  facing east/west; each drops into the other's fuel slot (2.x directions:
  east 4, west 12). Built first try at (−17, −55)/(−15, −55): 2 → 12 coal each
  in 45 s, later both full (50) and idle as expected.
- Mission run (`runs/20261121T220823-lead.jsonl`): "a working drill on every
  patch near spawn", 30 actions: **45 turns, $0.387**. Lead collected coal
  (68 + 32), refuelled iron drill/furnace and chest drill, crafted 3 furnaces,
  6 gears, 2 drills, a chest, built the stone drill + chest, recalled agent_2
  and agent_3 (agent_3 took over refuelling), and reported honestly that
  copper failed.
- Copper failures were tool bugs: (1) output-spot search offered half-tile
  centres for a 2×2 furnace; the mod moved it one tile and exact placement
  raised. Fix: candidates aligned to the entity's grid. (2) The failed build
  left the furnace behind (three strays blocked the best spots). Fix: pick up
  the misplaced output too. (3) `refuel` walked to the drill's centre; the
  adjusted goal fell inside the adjacent furnace → `no_path`. Fix: walk to a
  free character spot beside the entity. After fixes: strays removed, copper
  drill + furnace built first try at (−24, 39)/(−24, 37), 7 plates in 30 s.
  Output furnaces now get 5 coal.
- Result: every patch near spawn has a working drill (coal: chest drill +
  pair; iron, copper: furnace; stone: chest). Render: `renders/base.png`.

Agent-2 "stuck" (user, after the run): mid-run it snagged on a one-tile
notch in a lake shore at (−126, −538); recovery backed off and detoured
twice and it continued (leg 1,106 ticks vs ~470). It then stopped 130 tiles
short of base because the lead used `explore` (800-tile cap) for travel, and
stayed idle. Fixes: `goto(agent, x, y)` tool; `wait_for_reports` lists
`idle_agents` and the prompt asks the lead to keep them busy. Candidate for
mod 0.1.7: pathfind with a wider character box (~±0.35) so paths keep clear
of shoreline corners. Render: `renders/agent2-snag.png`.

Technology (user question, 2026-11-21): nothing was unlocked through the
admin API (no admin calls in any transcript). Base 2.x has **trigger
technologies**: steam-power completed when furnaces had produced 50 iron
plates and electronics at 10 copper plates. Next: automation-science-pack,
triggered by crafting a lab (10 gears + 10 circuits + 4 belts, about 42 iron
+ 15 copper plates). The lead now sees researched/next technology and
unlocked recipes in `world_summary`, gets `research_completed` in
`wait_for_reports` (also announced in game chat), and has a `recipe` lookup.

Still open for E11/E12: fuel logistics (burner drills on ore need ~1 coal /
27 s; a lead spends many turns refuelling: burner inserters from the coal
chest would automate it); action budget per turn (the lead serialises
one-agent tasks; idle agent_2 was unused); recording agent ownership of
structures.

**E12 Belts, inserters and layout templates** — `done` 2026-11-21.
Target (user): smelting columns like the classic early layouts: two furnace
rows along a belt carrying ore and coal on separate lanes. Splitter and
underground belt are **locked** (`logistics`, needs red science + powered
lab); transport-belt and burner-inserter are available; inserter and
small-electric-pole are unlocked but need power. So the first column uses
belts, sideloading and burner inserters. Validate before missions:
- A. Belt runs/corners with 2.x directions (N0 E4 S8 W12); connection; flow.
- B. Belt observation tool: items per lane at a point; throughput over time.
- C. Drill → belt: which lane ore lands on.
- D. Lane control by sideloading: coal on one lane, ore on the other.
- E. Burner inserter: pickup/drop orientation; self-refuel from coal it moves;
  belt → furnace (ore to input, coal to fuel); furnace → belt/chest.
- F. Layout templates: `smelting_column(origin, n, ore)` → entity list, dry-run
  placement check, bill of materials; agents build; script verifies flows.
  The LLM chooses what/where, never single tiles.
- G. Ghosts first: show the plan in game, agents fill ghosts.
- H. Agent → agent handoff via chest; split a build list across agents.
- I. Deconstruct/repair mistakes.
Materials: an 8-furnace burner column ≈ 40 stone + ~140 iron plates; one iron
drill gives ~15 plates/min, so scale iron (3–4 drill→furnace pairs) first.
Reference (user clip of KatherineOfSky's guide, JDPlays-style column):
cross-section `feed | in-ins | furnace | out-ins | OUTPUT | out-ins | furnace |
in-ins | feed` = 11 tiles (+1 spare tile reserved for a later steel row), all
belts flowing the same way, 24 furnaces per side at 2-tile pitch = 48 for a
full yellow belt (15/s; stone furnace 0.3125/s). Coal: one lane covers ~666
furnaces, so coal takes a lane and ore the rest. ~30 electric miners per belt
(≈60 burner drills at 0.25/s). Guide's lane split = facing splitters +
undergrounds (locked here) → we sideload (D). Same footprint upgrades in
place (red belt + steel furnace).
- E2. Output burner inserters only carry plates: check whether 2.x burner
  inserters refuel from the furnace they take from; if not, the first
  column outputs to chests (or agents collect) until power (E13).
- Template ladder: burner column now → electric inserters + poles (E13) →
  splitter head (after `logistics`), same footprint. First build: 2×4
  furnaces (~2.5 ore/s, ~10 burner drills).

E12 results so far (2026-11-21, unattended; `scripts/e12_checks.py`,
transcript `runs/20261121T224255-e12-checks.jsonl`, test area x −64..−32,
y −16..16, admin fixture items, everything picked up afterwards):
- **Inserter direction = the side it picks up from** (north-facing picks from
  the north tile, drops south). Belts: direction = travel direction.
- A ✅ chest → inserter → 8 belts east → corner → 4 north: items arrive.
- B ✅ `belts.belt_state`: per-lane contents (line 1 = left, 2 = right).
- C ✅ a drill drops onto the belt lane nearest to it (drill facing south
  over an east belt → left/north lane; over a west belt → right lane).
- D ✅ sideloading: coal fed from the west only on the left lane of a
  north belt, ore from the east only on the right lane.
- E ✅ belt → burner inserter → furnace: coal goes to fuel (topped to 5),
  ore to input; 29 of 30 ore smelted; input inserters keep themselves
  fuelled from the coal they carry (1 coal held throughout).
- E2 ❌ output burner inserters do **not** take fuel from the furnace. With
  no coal one ran on its starting energy for 7 plates then `no_fuel`; with
  1 coal another moved ~14 plates. ≈15–20 plates per coal; 50 coal (one
  slot) ≈ several hundred plates. Template loads output inserters with
  coal; refuel rounds or electric inserters (E13) later.
- Mod 0.1.7 (deployed after baseline `2026-11-21-pre-0.1.7`, 29/29 base and
  Space Age): `place_entity` builds a matching ghost (revive) — G basis;
  walking **stall nudging** (8 ticks without movement → 45°/90° side steps,
  skip waypoint after 6). `scripts/snag_repro.py` replays three known
  snags with raw walking: 0.1.6 all stalled; 0.1.7 all completed (end gap
  0.18 / 1.0 / 0.72). A wider pathfinding box was tried first and made no
  difference (reverted): the cause was 8-way steering, not path clearance.

E12 F/G/H (2026-11-21, unattended):
- `scripts/layouts.py` `smelting_column(origin, n_per_side, flow, ore)`:
  guide cross-section in a local across/along frame rotated to any flow;
  head = per feed belt a coal hopper sideloading from outside and an ore hopper
  sideloading from inside (feed belts start one tile earlier so both join
  mid-belt, not on a curve); tail = collector inserter + chest. ASCII preview
  caught two bugs before placing (right output inserters facing the belt; ore
  feeder on the first belt tile). 2×4 bill: 8 furnaces, 21 burner inserters,
  36 belts, 5 chests (+ start coal).
- Fixture build (`scripts/e12_column.py`, `runs/20261121T225235-e12-column.jsonl`,
  render `renders/e12-column.png`): 70 ghosts placed, agent filled all 70 (0
  left) in 31 s; 53/60 ore came out as plates at the collector within ~70 s.
  Shortfall: 20 coal per side didn't reach the last furnace each side → **start
  coal ≈ 6 per furnace** (input inserter tops a furnace to 5 and keeps 1).
- Ore-hopper inserters, like output inserters, carry no coal and ran dry →
  template now gives them 10 coal.
- `scripts/plans.py`: `find_site` (spiral search with dry run), `plan_layout`
  (ghosts + state/plans.json), `build_plan` (fill ghosts the agent has items
  for, nearest first; skips ghosts already built, so agents can share a plan),
  `load_plan` (fuel inserters, stock hoppers), `plan_status` (missing items,
  furnace states, hoppers, collector, inserters without coal). Tested on a
  1+1 column: 34/34 built, loaded, plates at the collector.
- H: agent → chest → agent handoff works (`deposit` + `collect`).
- All fixture-built entities were removed and fixture items cleared from
  agent inventories afterwards; agents carry only what they produced.
- Renderer now draws belts (with direction), inserters and ghosts in close-ups.

**E12 mission run** (unattended, 2026-11-21, `runs/20261121T225959-lead.jsonl`,
render `renders/column-mission.png`): "build a 4-per-side iron smelting column
from agent-made materials". **Built and running: 58 turns, 52 actions, $0.80.**
- Lead: find_site → plan_layout at (−45, −4) → split work (agent_3 gears,
  21 inserters, 36 belts; agent_1 13 furnaces from the stone chest; agent_2
  wood → chests), handed 6 furnaces agent_1 → agent_3 via deposit/collect,
  had agent_3 build 3 more iron drill→furnace pairs, hand-mined ~220 ore and
  ~300 coal, build_plan from three agents (17 ghosts skipped as already
  built by others), load_plan, plan_status. Collector: 100 plates at finish,
  160 later. Honest summary including what limits it.
- First attempt failed before spending: 19 `strict` tools exceed the API's
  grammar limit ("compiled grammar is too large"). Dropped strict; the lead
  now validates required fields and returns tool errors to the model.
- Failures found and fixed afterwards: (1) `load_plan` "out of reach": the
  approach walk wasn't checked; now `_near` verifies and retries from other
  sides (agents block each other near shared hoppers). (2) `gather` "resource
  not within reach": walk's 3-tile arrival tolerance > 2.7 mining reach; now
  `reach_resource` re-targets until < 2.4. (3) `load_plan` added a fixed amount
  per hopper in position order, starving the right coal hopper; now it tops
  up to targets, emptiest first.
- **Coal is the bottleneck.** After the run every iron drill was `no_fuel`
  (6 coal each lasts < 3 min) and the coal chest drill had stopped, so its
  chest was empty. New `upkeep(agent)` behavior/tool: refuels coal drills
  first, takes coal from the self-feeding pair's fuel banks (keeps 10) and
  coal chests (never plan hoppers), then everything below threshold. One
  round fetched 80 coal and restarted all near-base drills.
- Next: hoppers are hand-fed and coal is marginal (~0.7/s produced vs ~0.6/s
  burned). Automate: more coal drills (pairs + chest), ore from drills onto
  the feed belts instead of hand-loaded hoppers, then power (E13).

Unattended round 2 (2026-11-21, "proceed through E13"):
- **Coal**: agent_1 built 3 more coal drills with chests from agent-made parts
  (scripted). `upkeep` now refuels coal drills first, draws from coal chests
  and the self-feeding pair's fuel banks (keeps 10), never plan hoppers, and
  covers boilers. Rounds of 16 entities / 142 coal are routine.
- **Belt-fed column** (`scripts/e12_ore_line.py`, render `renders/base.png`):
  route search found crash-site wreckage blocking every lane (manual build
  checks treat wrecks as obstacles); agent_2 mined 8 wrecks (1 plate). Route
  x −30.5 → y 2.5 → x −39.5: 43 belts, 6 burner drills facing the belt on
  the iron patch, 2 burner inserters lifting ore into the two ore hoppers. All
  agent-made, ghosts first, built by two agents in parallel. **129 plates in
  3 min** at the collector with no hand-fed ore. Limit now: the single burner
  collector inserter (~0.7/s).
- Mod **0.1.8**: `lab`/`lab_input` inventory name; agents trapped by entities:
  building moves overlapped agent characters to a free spot (engine's
  move_stuck_players only covers players); walk_to frees an overlapping
  character, and when merely wedged in a gap (pathfinder can't start) starts
  the path from the nearest free spot. 31/31 base + Space Age. (Live case:
  agent_3 wedged 0.09/0.12 tiles between a furnace and a drill the lead built.)
- Mod **0.1.9**: agent hand-crafting didn't reach force production statistics
  (0 gears, 0 labs counted; only furnace output), so craft-item trigger
  research could never fire for agents. Crafts are now recorded and
  craft-item triggers complete when prerequisites are done, as for players.
  32/32. Live: crafting a lab completed automation-science-pack.

**E13 Power** — `done` 2026-11-21 (`scripts/e13_power.py`, `e13_resume.py`,
render `renders/e13-power.png`).
- Fluid geometry read from prototypes (pump 1×1 output behind; boiler 3×2
  water at both short ends, steam out front; engine 3×5 steam at both ends);
  `layouts.steam_chain` solves boiler/engine positions from a pump spot by
  rotating the port offsets; `find_steam_site` brute-forces valid offshore
  pump spots (engine check) — the mod's `get_placement_cues` returned none.
  Site: pump (49.5, 13.5) facing east on the spawn lake, boiler (47.5, 14),
  engine (47.5, 17.5).
- Build issues fixed on the way: pole spots must be tile centres (the mod
  snapped them and exact placement rejected it); a symmetric steam engine's
  ghost stores direction 0 for 8, so plans now read back ghost directions;
  leftover snapped ghosts needed a wider cleanup radius; a `.format` Lua
  template called raw turned a filter into a nested table and listed every
  entity on the map.
- Result: pump working, boiler full_output, engine running, 10-pole line over
  ~70 tiles, **two powered labs**; agents crafted 20 red science, loaded the
  labs and **researched automation in ~60 s** (0.3 → 0.6 → 0.9 → done).
- Lead tools added: `research`, `load_labs`, `upkeep` (22 tools).
- Open: iron furnaces fill to 100 plates and their drills stop
  (`waiting_for_space`) — collect or add output inserters/chests; collector
  inserter throughput; electric inserters now possible (power is on);
  `logistics` (splitters, undergrounds) next; coal stays tight.


### E14 — spindle-next controller through the gateway (2026-11-22)

Setup: `scripts/gateway.py --world dev`, controller `agents/lead-a` (spindle-next, Sonnet 5,
plugin `spindle-plugin/`), started with `scripts/run_controller.sh lead-a`. lead-a held
agent_1 and agent_2 and took agent_3 from the pool itself.

- Run 1 (7 min): **$13.19 against a $5/day cap, 314 model calls.** No gateway event ever
  reached the model. Events were sent as pi follow-ups; one queued during the turn that
  called `fac_wait` made pi `continue()` after the stop, which resumes from the tool result
  *without* delivering the queued message. Blind run → `fac_wait` → stop → blind run, while
  the agent polled `fac_jobs` for results it never saw. Context grew to 419k tokens.
  The spend cap only held new events, so it could not stop a run already going.
- Fixes: events are always delivered as steering (injected before the next model call),
  plus `setQueuedHandler` keeping queued messages so spindle turns them into steering; the
  spend cap stops the run (`requestStopAfterTurn`) and refuses every tool once over budget.
  Debug trail in `agents/<name>/.pi/factorio-debug.log`.
- Agents hand-mined while stores were full (user observation; at the time 347 stone,
  1643 iron plates and 799 coal sat in chests). New gateway tools: `stocks` (stored items,
  nearest first, plan hoppers excluded) and `fetch` (collect from stores, hand-mine only the
  shortfall). Shared rules (`agents/shared/FACTORIO.md`) tell controllers to use them.
- Run 3 (4 min, fresh session): 14 runs, 16 events delivered, **$0.34**, context 37k at the
  end. Bodies fetched 150 iron plates, 30 copper and 30 stone from stores (nothing
  hand-mined), and lead-a crafted 4 assembling machines, belts and inserters toward M1.
- Run 4 (4 min, fresh session, **otari `or-glm-flash`** via `agents/pi-models.json`, key
  `OTARI_FLEET_API_KEY` from doppler): 8 runs, 13 events, **$0.026** by pi's price table
  (13× cheaper than Sonnet on the same test). Sensible play: claimed M1, checked stocks,
  fetched, crafted, planned two smelting columns. It noticed both plans got the same id: plan
  ids were `len(plans)+1` and E13's cleanup had removed plans, so an id was reused and the
  iron plan was overwritten by the copper one (fixed: `plans._new_id`). The overwritten
  plan's ghosts are still in the dev world, unplanned.
- Spend accounting: this project's model calls total $15.36 (lead.py $1.27 on 2026-11-21,
  spindle runs $14.09 today, $13.19 of it the runaway run 1). Controllers now default to GLM.
- Duo run 1 (8 min, both controllers on GLM, $0.06): they agreed a split by message (lead-b
  smelting/coal/intermediates, lead-a science) and found the gap themselves: no general
  placement tool, so crafted electric drills and assemblers had nowhere to go, and the steam
  plant and labs were invisible (`structures` only lists burner-era entities).
- New gateway tools (`scripts/building.py`): reads `entities`, `find_spot` (tile-aligned,
  `on_resource` for drills); jobs `place`, `place_many`, `pickup`, `set_recipe`, `insert`,
  `extract`, `rotate`, `place_blueprint`, `capture_blueprint`, `place_pole_line`, and
  `keep_fueled` (standing upkeep duty, one report per duty). Verified: electric drill on iron,
  assembler set to gears and working on steam power, plates in and out, rotate, pickup.
  `place` steps clear and retries when the body stands on the footprint.
- User observation: bodies hand-mined in a drill field with ore in the chest and drills out of
  coal. Shared rules now rank stores > drills > hand-mining and ask each controller to name a
  fuel keeper running `keep_fueled`; the start prompt says so too.
- Duo run 2 (8 min, $0.08): lead-b labelled agent_3 fuel keeper on `keep_fueled`; first real
  lease trade (lead-a offered agent_1 with 12 drills, 4 assemblers and poles; lead-b accepted
  and claimed M1); hand-offs through a chest by the steam plant; no hand-mining. lead-a twice
  cancelled its own keeper to use its last body for other work. `place_pole_line` failed on
  its last pole: a free spot snapped to a tile centre landed on a burner drill. Fixed (spots
  from `find_spots`, existing poles reused); the retry completed the line, and the iron patch
  is now on the labs' network.
- Rules revised with the user: one fuel keeper for the whole base, agreed between the
  controllers (3 bodies is a deliberate constraint for now); and "anything a body carries or
  tops up is the next thing to automate": coal by belt (drills → belt → burner inserters) or by
  chest clusters, electric drills where power reaches. New `place_belt` job (axis-aligned
  waypoints, whole route checked up front, existing correctly-facing tiles kept). Verified: a
  9-tile L-shaped belt with correct directions, idempotent re-run, blocked route refused with
  the blocked tiles named.
- Duo run 3 (10 min, $0.24): agreed on one keeper (agent_2, lead-a) and traded agent_3 to
  lead-a; built 4 red-science assemblers, a second and third steam engine and pole lines. M1:
  iron 31/min, copper 9/min, red science 0.8/min, 1 assembler working, drills not yet working.
  Problems the user spotted: (1) lead-b's builder walled itself in with edge-to-edge electric
  drills and had to pick one up to get out; fixed with a 1-tile default gap in `find_spot` for
  entities bigger than 1x1 and far-side-first ordering in `place_many`. (2) lead-a cancelled
  the keeper's duty to load labs and furnaces ran dry; cancelling `keep_fueled` now needs
  `end_duty=true` and a reason and wakes every controller (`duty_ended`). Also: six hand-picked
  offshore-pump positions failed; `find_spot` now uses the manual build check (water edge and
  direction respected) and the rules say to use it before placing anything.
- Open: `fetch` of an item with no stores (electronic-circuit) "succeeds" with `got: 0`;
  should be reported as short more loudly. Turn cap and loop guards from gothmud not ported
  yet. lead-b not yet run alongside.


### E15: Space Age play world sa-1, first sessions (2026-11-22)

`scripts/new_world.py sa-1 --space-age --bodies 3 --split lead-a:1,lead-b:1`: seed 4057665392,
enemies off (peaceful, no_enemies_mode, enemy-base size 0, no expansion), mod 1.0.0, three bodies.
Space Age rocket path: 29 techs, red/green/blue only, 50 rocket parts of 1+1+1 (missions updated).

- Session 1 (15 min, $0.13): about 8 messages to settle roles because proposals crossed (each
  accepting the other's earlier plan). The keeper started `keep_fueled` with 2 furnaces to
  tend and stood idle beside the spawn chest, while 60 iron ore sat in that chest next to two
  fuelled, empty furnaces. Bodies jammed at the spawn chest. An operator message (new
  `operator` gateway identity) pointed this out; lead-b relayed it and they acted on it.
  Result: 2 furnaces, a chest, electronics.
- Fixes: `keep_fueled` refused until 3+ burner drills or a boiler; `progress` lists stalls;
  rules for a tie-break (lead-a's latest proposal wins), chests off walking routes, and people
  in the game.
- Game chat: the server writes `--console-log data/console.log`; the gateway follows it and
  sends player chat to controllers (@mention to one, plain to both) as wake messages; new `chat`
  tool for replies. No mod change.
- Session 2 (25 min, continuing sessions; about $1.07 lead-a, $0.27 lead-b): **M0 done**:
  steam engine, 2 labs, automation researched; 4 burner drills; M1 started (iron 16/min,
  copper 7/min, red science 0.6/min). Chat worked both ways: both controllers answered the
  user's "what are you working on?"; on "body-2 is stuck beside body-1" both replied and moved
  bodies; lead-a asked the human a Factorio question (dry pipe behind the offshore pump; it was
  mid-build). lead-a made 157 runs (one per wake), so continuing sessions get expensive as
  context grows; watch this.
- User note: bodies kept their spawn labels (body-1..3). Labels are now gateway-managed:
  `<holder>/<role>`, updated on every lease change; `set_label` sets the role only.
- Session 3 (45 min, fresh sessions, leads on GLM + reviewer on Sonnet; lead-a $0.71, lead-b
  $0.46, reviewer $0.52): **iron-plate 63/min (M1 criterion met)**, 4 electric drills on a pole
  line, belts and 17 inserters, a smelting column at the iron patch, logistics and
  electric-mining-drill researched. 3 of 7 M1 criteria met; copper (0.3–14/min) and red
  science (0–6/min) still open. The reviewer's suggestions tracked the real state well
  (hand-fed furnaces → inserters; unpowered drills → pole line; ground-output drills; boiler out
  of fuel) and followed up on unfixed items checkpoint to checkpoint. It also weighed a human's
  chat suggestion (centralised smelting). It wrote 7 reviews instead of 2–3 because it woke
  on every research and mission event; it now wakes only on checkpoints, messages and chat.
- Bodies wedged repeatedly (user screenshot: the keeper between a furnace, a drill and a pole).
  Cause: the walk helper's stall check excluded walks with a `path_id`, and the mod keeps the
  path_id for the whole walk, so stalls on a path were never detected. Fixed (stall after
  4 s without movement on a path, 6 s grace before the first move), applied by restarting the
  gateway mid-session; controllers reconnected by themselves.
- That restart orphaned agent_1's in-flight walk: the mod refused every new walk with
  "Agent is already walking" for ~6 minutes (lead-a and the reviewer reported it as wedged).
  Fixed: the gateway stops walking/mining on all bodies at start, and the walk helper clears an
  orphaned walk and retries. Controllers now get a `gateway_restart` notice on reconnect.
- Session 4 (45 min; lead-a $1.32, lead-b $1.63, reviewer $0.19): **copper 37/min and red
  science 9.9/min met**; 5 of 7 M1 criteria now met once each (iron hit 79/min last session
  but was 2.6/min at the end: 10 electric drills backed up/unpowered). Plant: 10 electric + 10
  burner drills, 20 furnaces, 129 belts, 25 burner inserters, 5 assemblers. Flows: iron ore 9
  drills → belt, furnaces fed 7 drill / 6 inserter / 7 hand. Carrying still heavy (1079 iron
  plates, 813 copper plates by hand in the reviewer's window). The user built a coal box for the
  boiler and a box feeding both labs and told lead-a in chat; lead-a used them.
- Leads were expensive this time: 187 and 175 runs in 45 min (a turn per job result, many
  short jobs). Reviewer down to 4 runs with the wake filter.
- Movement: the user saw a body struggle 20 s to reach the lab chest and the keeper jitter in the
  same pocket. Two causes: `_near` aimed 2 tiles from the target (inside a pocket of labs,
  inserters and poles) although reach is 10; and stall detection only checked "not moving", which
  a twitching body never is. Fixes: approach from the open side and stop ~5 tiles short (the same
  chest: 91 s → 2 s); stalled = under 1.5 tiles of progress in a 4 s window. Two mid-session
  gateway restarts applied them. Start-up race (event before on_start_prompt) fixed for next time.
- Session 5 (45 min; lead-a $1.35 / 221 model calls, lead-b $0.53 / 65, reviewer $0.41 / 18;
  leads batched events over 15 s): **a step back**. End of session: iron 0/min, copper 15/min,
  red science 1.8/min (green 1.4/min started), 0 of 12 electric drills and 0 of 7 assemblers
  working. All 12 electric iron drills sat on `waiting_for_space` the whole session: the belt end
  at (52.5,-84.5) never drained. The reviewer flagged it at every checkpoint; lead-b reported it
  fixed when it was not (it trusted its jobs' results, not the drill status). lead-a took all three
  bodies for a green-science chain, leaving lead-b with none, and the furnace imbalance near
  (-54,-23) (7 full_output / 12 no_ingredients) stayed open for a 4th checkpoint. Hand-carried
  iron plate rose to 1289. The user added a 3rd boiler and engines in game.
- Cost: runs down (lead-a 98, lead-b 29 vs 187/175), but the leads' context is 150–270k tokens
  per call because `continue_session: true` carries every earlier session. That is now the main
  cost, and stale history may be part of why leads believe old fixes. Next: fresh session (or
  compaction) per block, and a "verify by status" rule: a fix is done when the stall report
  says so.
- Replay recorder (docs/viewer.md) on from the gateway start after session 5.
- Session 6 (45 min; fresh lead sessions with a fac_reports handoff, each lead keeps a body,
  "fixed means the status says so"; lead-a $0.44 / 131 calls, lead-b $0.28 / 100, reviewer
  $0.38 / 13; total $1.10 vs $2.29): **recovery**. Iron 45.6/min at the end (51.9 at the last
  review), copper 34.5/min (met), carrying down to one job. lead-b automated the west copper row
  (belt + inserters draining the backed-up furnaces) and checked it by status. Still open: 11 of
  12 electric iron drills on `waiting_for_space` (the belt end at (52.5,-84.5), now 3 sessions),
  the furnace row split 8 full / 8 starved, red science 0 at the end (labs missing packs).
  Context per call now starts at ~12k and grows to 100–134k by the end of a session.
- Session 7 (45 min; new: templates, save_template, ghost plans, the connection check in every
  build job and in reports; lead-a $0.90 / 204 calls, lead-b $0.37 / 118, reviewer $0.29 / 11;
  total $1.56): **best yet**. Iron 76/min and copper 41/min (both M1 targets met), 10 of 12
  electric drills working (2 before). lead-a traced the drill jam with the connection check: five
  dead belt ends and a 79-belt closed loop; terminated four ends with chest + inserter. It also
  found the lab feed's filter inserter only passed green packs (250 red stranded). Broken
  connections 7 -> 4. Still open for M1: 4 assemblers working (1), red science 5/min (0.5).
  They called check_connections 8 times; looked at templates once but placed none (the work was
  repair, not new blocks). lead-a's context reached 190k by the end (204 calls).
- Memory built after session 7 (live from session 8): world notes, shared lessons curated by the
  reviewer, wake seed at start, session_ending warning (scripts/run_session.sh).
- Session 8 (45 min; first with memory: notes, shared lessons, wake seed, session_ending; the user
  had restored the lab corner; lead-a $0.50 / 154 calls, lead-b $0.47 / 154, reviewer $0.41 / 10;
  total $1.38): iron 91/min and copper 34/min (both met), green science started (3.1/min); lead-b
  built a 12-furnace smelting column from a plan (94/94 ghosts). Memory: 18 world notes (with
  repeats: now deduplicated), 7 lessons proposed, 6 accepted by the reviewer, 1 rejected as a
  duplicate and merged. The operator retired L4 (a wrong claim that the drill check gives false
  positives). Problems: the connection check crashed once undergrounds existed (2.x has
  underground_belt_neighbour, not neighbours): build-job checks ran (86 results), but the last
  checkpoint's connection summary failed once undergrounds were built; and the session_ending text said "finish or cancel your jobs", so lead-a cancelled the
  fuel keeper and the base starved at the end (0 electric drills, 0 assemblers in the end
  snapshot). Both fixed.
- After session 8 (the user's call): missions chased plate rates, so the base overbuilt iron
  (a second iron column with iron already over target) while science starved. Missions M1-M3
  are now science used by labs (`consumed`) plus techs on the rocket path (`research_path`; 7
  of 29 done); plate rates are planner-derived notes, not goals. Added fac_plan_production
  (game recipe data, bottlenecks and surplus; in every checkpoint) and the playbook
  (fac_guide: progression, science, smelting, power, belts-inserters, main-bus; strategy from
  the wiki's quick-start and main-bus tutorials, numbers from the game).
- Session 9 (45 min; first under the science missions; lead-a $1.07 / 174 calls, lead-b $0.90 / 165,
  reviewer $0.36 / 10; total $2.33): **poor**. Red science peaked at 5.3/min (lead-b walked copper
  in and built a gear line) but ended at 1.6/min; iron fell to 8/min (34 furnaces: 24 full
  output, 10 no ingredients). Neither lead called plan_production, guide or rebuild_start: the
  start prompt still named only the old tools. Two WRONG lessons were accepted: L10 (inserter
  direction = drop side; the game says pickup side for all 124 inserters) and L11 (place_belt
  flows last->first; the real cause: placing a belt over an existing one keeps its old
  direction, fast replace). lead-a's correct counter-lesson was rejected as a duplicate of L10.
  The leads then spent much of the session on belt and inserter orientation. Fixes: operator
  retired L10/L11 and added correct L13/L14; the reviewer must now require evidence for lessons
  about tool or game behaviour; place_belt rotates existing belts and reports WRONG_DIRECTION;
  memory writes locked (3 notes failed on a temp-file race, retried OK); start prompt and lead
  checkpoints point at plan_production, guide and rebuild_start. Context rose to 256k (cost).
- Session 10 (30 min; **model comparison**: lead-a on Sonnet 5.5, lead-b on GLM, reviewer on
  Sonnet 5.5; lead-a $0.57 / 17 calls, lead-b $0.76 / 132, reviewer $0.21 / 4; total $1.54): the
  base started with the power out (keep_fueled ends with each session). lead-a saw it at once and
  restarted the keeper, then lent its building body to lead-b and waited 11 minutes; it never
  used the planner or guide. lead-b did the repairs (75-belt loop, 22-tile copper gap, a 140-tile
  coal belt); red packs 2.5-3.2/min mid-session, then the red assembler ran out of copper; iron
  0/min (12 electric drills still blocked). lead-b proposed "T-merges don't transfer"; the
  operator checked both joins in game (a corner and a side-load, each blocked by a lane packed with
  the wrong items), rejected it and added L15. The reviewer had rejected lead-b's earlier, correct
  side-loading lesson for lack of evidence. Model history from the transcripts:
  docs/model-history.md (scripts/model_history.py, labels in docs/sessions.toml).
- Session 11 (30 min; first with 5 bodies, critical checks, the right-now line and idle wakes;
  lead-a Sonnet 5.5 $1.14 / 35 calls, lead-b GLM $1.03 / 129, reviewer $0.20 / 3): **the priority
  took, the build didn't land.** Both leads put power first within a minute; lead-b worked the coal
  belt to the boilers all session (~60 tiles around trees and a crossing) but a one-tile gap at
  (44.5,-58.5) kept coal from the boilers (power_fuel still 0/3). lead-b also re-automated copper
  to the red assembler and found a backwards inserter putting red packs on the copper column; red
  reached 4.4/min mid-session, green 1.3. lead-a (Sonnet) was passive again with bodies to spare
  (hand-carried 2000 ore, parked a body). Harness gaps: no belt-trace tool (lead-b probed with ~30
  scoops), trees invisible in reads, rotate by steps. right-now: 180 injections, 0 failures; idle
  wakes: 10.
- Session 12 (30 min; models swapped: lead-a GLM, lead-b Sonnet 5.5; keep-busy prompt; trace_belt,
  tree-clearing place_belt, rotate to a direction): **power_fuel passed**: lead-b traced the coal line,
  found the missing tile and filled it; boilers fed by belt, no keeper needed. lead-a found why the
  electric-drill field jammed (it drained only through a ~4/min gear inserter) and built a trunk;
  its loader removal reopened furnace_fuel. lead-a hit a per-day $5 cap 18 min in (earlier Sonnet
  runs that day) and was restarted at minute 20. Found after: the right-now line had broken
  Anthropic prompt caching since session 11 (marker on the changing line: lead-b billed $8.32,
  ~$1.08 with the fix); fac_place can't make underground exits; trace crashed on undergrounds.
  All fixed (marker moved, per-session cap, fac_place_underground, trace/critical use
  underground_belt_neighbour). Sonnet vs GLM at about the same cost; each made one key find.
- The user's read of the builds: agents struggle to connect machines (belts, inserters,
  assembler I/O). They rebuilt a working lab feed into two runs; the green-science area has
  chests and inserters that connect nothing. Nothing tells them a build is broken: jobs report
  "placed N". Plan: a connection check after every build job, then a template library
  (named, tested layouts with marked input/output points).

### Parked

**Enemies.** Off now. When relevant: avoidance (keep explore legs outside a
radius of known spawners/worms, from E7 memory) is driver-side and cheap.
Run-and-shoot under attack needs tick-level reaction (`shooting_state`,
retreat pathing through terrain) and belongs in the mod, not the driver.
Revisit only after E9.

**Logistic robots** (the user, 2026-11-23). Once logistic robots are researched, logistic chests
work differently: a provider chest is emptied by robots and a requester chest filled by them, with no
inserter or belt involved. Some strong bases replace most belts with bots, mainly to save space; belts
still carry more per lane, so bots suit low-volume, many-item logistics (mall, building supplies) and
belts suit bulk flows (ore, plates, science). What has to change then:
- `scripts/planner.py` stores: a provider/storage chest in a logistic network is not stranded
  (robots unload it); a requester chest is fed. Today any chest nothing unloads by inserter counts as
  stranded.
- `scripts/critical.py` fuel sources: a requester chest feeding boilers/furnaces is automatic, not
  "filled by hand".
- `scripts/connections.py`: "nothing loads/unloads" checks should treat robot-served chests as served.
- Rules and the guide: when bots beat belts (many item types, low volume, tight space) and when not.

**UDP notifications.** Polling is enough for walking/exploring. Add the
listener when latency or RCON load matters, after fixing the failure
notification contract (see the follow-up risks in docs/origins.md).

## Log

The experiment log ends with E15 (2026-11-22). From then on, play sessions are recorded in
`docs/sessions.toml` (sa-1 sessions 1-38, then sa-2) and summarised in `DEVELOPMENT-HANDOFF.md`.


- 2026-11-22: mod 0.2.0 deployed (fleet, building verbs), 1.0.0 in source (deconstruct, requests); gateway (core, websocket server, client, tokens); spindle-next plugin and two controller dirs; E14 smoke runs, event-delivery loop and spend cap fixed, stocks/fetch.
- 2026-11-21: E1 survey run over RCON; queue written.
- 2026-11-21: E3, mod 0.1.5, E4 done (user watching via /watch).
- 2026-11-21: E6 explore_leg + E7 minimal memory; 5 new patches found.
- 2026-11-21: E9 parallel explorers with stuck recovery; E8 parked.
- 2026-11-21: E10 first LLM lead run (Opus 5.5, $0.09, 3 patches).
- 2026-11-21: Walking recovery fix; E11 first agent-built drills, all transfer types; mod 0.1.6.
- 2026-11-21: E11 lead build tools, drill pair, drill on every near patch ($0.39 run); render_map.py.
- 2026-11-21 (unattended 2): coal drills, belt-fed column, mods 0.1.8/0.1.9, E13 power + automation researched.
- 2026-11-21 (unattended): E12 checks, mod 0.1.7 (ghost revive, stall nudging), smelting column template + ghost plans, column built by the lead from agent-made parts ($0.80), upkeep behavior.
- 2026-11-21: E2 run with user joined from another machine (needed manual
  mod ZIP copy: Sync can't fetch non-portal mods). Driver helpers in
  `scripts/driver.py`.
