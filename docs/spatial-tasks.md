# Spatial tasks: can a model build by hand?

Status: design, 2026-11-26, decisions recorded ("Decisions" below). Nothing built yet. Code goes in `spatial/`.

## Why

Four sa-2 sessions and 38 on sa-1 point the same way. Models handle intent well: they pick up goals, coordinate,
adapt, and push progress along by brute force (hand-feeding, more bodies). They fail at spatial construction:
which way a belt flows, which lane an item lands on, which side an inserter picks from, what a splitter does, how
far a pole reaches. Almost every free-hand failure in the play sessions was geometry.

The play sessions can't measure that cleanly. One geometry mistake costs a 45-minute session, its cause is buried
under walking, inventory, leases and jobs, and every session also found harness bugs. A placement failure and a
harness failure looked the same, so a model comparison (GLM against a looping model such as Inkling 2) could never
be fair.

This splits the project's questions in two:

- **Can a model play Factorio?** Spatial tasks (this document): short, isolated, graded by the game.
- **Can a Factorio playthrough be scripted?** Whatever the harness automates (the gateway, the playbook). Useful,
  but it measures the harness, not the model.

Spatial tasks also give the benchmark the project wanted (docs/benchmark.md) and, later, an environment for RL.

## What a task is

A small, fixed piece of a factory with one thing to build:

- **Setup:** an area (at most about 32x32 tiles) with what is already there: resources, machines, belts, chests,
  obstacles (rocks, water, a building to route around). Pre-placed entities are locked: the model can't remove them.
- **Goal:** one sentence a player would understand, e.g. "Get coal from the drill to the furnace's fuel slot."
- **Allowed items:** what the model may place, with counts (e.g. 40 transport-belt, 2 underground-belt pairs,
  4 inserters). Counts make "build a belt around the whole map" fail.
- **Check:** what the game must show after N ticks (below).
- **A reference solution** that passes and **known-wrong solutions** that fail (the grader's own tests).

Nothing about bodies: no walking, no reach, no inventory beyond the allowed items, no crafting, no power
infrastructure unless the task is about power. A failure can only be the model's placement.

### Task file

One TOML file per task in `spatial/tasks/`:

```toml
id = "belt-turn-01"
title = "Drill to chest, around a corner"
goal = "Get the iron ore the drill mines into the chest."
area = [[0, 0], [16, 12]]            # tiles; the model may place only inside
ticks = 1800                          # 30 s of game time, then check
allowed = { "transport-belt" = 30 }

[[given]]                             # locked
name = "burner-mining-drill"; position = [2, 2]; direction = "east"; fuel = { coal = 20 }
[[given]]
name = "wooden-chest"; position = [13.5, 9.5]
[[resource]]
name = "iron-ore"; area = [[1, 1], [5, 5]]; amount = 5000

[[check]]
kind = "items_in"; entity = "wooden-chest"; at = [13.5, 9.5]; item = "iron-ore"; at_least = 5
```

Check kinds (each a few lines of Lua in the grader):

| kind | passes when |
|---|---|
| `items_in` | an entity holds at least N of an item (chest, furnace input or fuel slot, assembler input) |
| `lane_only` | the belt at a tile carries only the listed items, on either lane or a named lane |
| `lanes_split` | two belts (or two lanes) each carry only their own item |
| `powered` | every listed entity has power (status not no_power or low_power) |
| `working` | at least N of the listed machines report working |
| `nothing_on_ground` | no items spilled on the ground in the area (a drill or inserter dropping onto nothing) |
| `within_budget` | placed counts are within `allowed` (always on) |

A result reports every check, not only the first failure, plus measured numbers (items delivered, per-lane
contents), so partial credit and error categories come from the same run.

## What the model sees

The same task can be shown three ways. Comparing them answers whether the limit is the model or what it is shown.

1. **JSON:** entities with name, position, direction, and for belts their lane contents. This is what the play
   leads get from `fac_entities` today.
2. **Text grid:** one character per tile, coordinates on the edges, a legend:

   ```
        0123456789012345
      0 ................
      1 .ooooo..........
      2 .oDDDo..........     D drill (facing >)   o iron ore    # rock
      3 .oDDD>..........     > v < ^ belt flowing that way
      4 .ooooo...##.....     C chest   F furnace   i inserter (arrow = where it drops)
      ...
   ```

   Multi-tile entities draw their footprint; facing and drop points are marked. Lane contents are listed under the
   grid ("(6,3) left lane: 4 iron-ore").
3. **Picture:** a rendered PNG of the area (scripts/render_map.py draws from game data) for vision models.

Every view states the conventions once: coordinates are tile centres (x.5) for 1x1 entities, north is up (y grows
south), and directions are north/east/south/west.

## What the model does

**Placements**, as JSON:

```json
[{"name": "transport-belt", "position": [6.5, 3.5], "direction": "east"},
 {"name": "underground-belt", "position": [8.5, 3.5], "direction": "east", "type": "input"},
 {"name": "inserter", "position": [12.5, 9.5], "direction": "south"}]
```

Two modes, both supported from the start, always recorded apart:

- **One shot:** the task and the view in one message; the answer is the full placement list. The harness gives
  no feedback. A model that iterates internally (Inkling 2 loops inside its own reasoning, much like thinking)
  runs here: its loop is its own, and the result is what it submits.
- **Harness loop:** the model has tools: `place` (a list), `remove` (its own placements), `look` (the view again,
  after running the game for some ticks, showing where items went), and `submit`. Budget: **6 loops** (3 at first; GLM ran out of looks on the hard tasks)
  (a loop is place or remove, then look); submit ends it, and the last state is graded when the budget runs out.
  Measures what a player does against a live game: build, watch, fix.

Results always record the mode, so "internal loop, one shot" and "harness loop" are never compared as if they were
the same thing.

`look` shows the world, not the grade: belts with items on them, machines and their status, items on the ground.
Whether the check passes is only revealed on submit. Every view starts with an **alert summary**: what the game
itself flags with an icon (no power, low power, no fuel, output full, nothing to mine; inserters only for power and
fuel), items on the ground, and underground ends with no partner. Added after GLM saw two drills reading no_power
and said "all six powered". Caveat (user, 2026-11-27): it works for a 20x12 task area, but over a real factory the
same list would be long and mostly expected (a drill backed up on purpose), so it may not carry over as it is; a
play-world version would need scoping to the area being built. A variant that reveals the checks can be added later; it
would be its own mode in the results.

Placement errors (a collision, outside the area, over budget, an underground with no partner) are returned to the
model in loop mode, worded as the game would show them, and counted in both modes.

## Grading in Factorio

The game is the referee. A Python model of belts and inserters would drift from the real rules; side-loading,
splitter behaviour and inserter pickup are exactly where models fail, so the grader must not have its own opinion.

- **A grader instance:** a separate headless Factorio (its own write-data directory and port, base game only, no
  mod needed: placements go in with `surface.create_entity`), started once and driven over RCON. It never touches
  the play server or its saves.
- **Per attempt:** a fresh surface (lab tiles, no map generation), the task's resources and given entities
  created, the model's placements applied (each refused one becomes a placement error), the game run for the
  task's ticks (`game.speed` raised so 30 s of game time takes about a second), then the checks read back.
- **Parallel:** several grader instances on different ports for batch runs.
- **Later, for RL or large batches:** the engine's test-scenario mode can run a scenario with tasks and placements
  written into its `control.lua`, without a server at all (the mod's test runner uses it). Same Lua, no RCON.

Deterministic: same task, same placements, same result.

## Running and recording

`spatial/run.py --model or-glm-flash --view grid --mode loop --tasks all --repeat 3`

- Models through an OpenAI-compatible chat API (otari covers GLM, local Qwen and other open models) or the
  Anthropic API. Keys only through Doppler.
- A fixed system prompt per view and mode, hashed into each result, so a prompt change is visible in the record.
- `spatial/results/<run>.jsonl`, one row per attempt: model, view, mode, task, repeat, pass/fail, each check with
  its measurements, placement errors, turns, tokens in and out, seconds, prompt hash, harness commit. The
  transcript is saved next to it.
- `spatial/report.py`: pass rate per model x view x mode, per task, with error categories (wrong direction, mixed
  lanes, unpowered, spill, collision, over budget).

## First task set

Drawn from what went wrong in sa-2. Each is small enough to solve in one or two turns by someone who knows the
rules.

| id | goal | the rule it tests |
|---|---|---|
| belt-straight | drill output to a chest in a straight line | belt direction; a drill drops at its front |
| belt-turn | the same around a corner | corner belts follow the next tile |
| underground-obstacle | past a row of rocks | underground pair: entrance faces the flow, max gap |
| inserter-feed | belt to a furnace through an inserter | inserter direction: picks from behind, drops in front |
| two-items-two-ports | coal and copper ore from two drills to two ports, each port only its own item | no merging; a splitter doesn't sort |
| sideload-lane | put coal onto one lane of an ore belt | side-loading fills the near lane |
| power-drills | power 6 electric drills from a given pole | pole reach and supply area; big vs medium |
| port-underground | feed a template's underground exit port from outside | pair an entrance with an existing exit |

### Second task set (2026-11-28)

The steps between the first set and the final exam: fluids, splitters, and a first assembler.

| id | goal | the rule it tests | wrong solutions (what they fail) |
|---|---|---|---|
| pipe-cross | water and crude oil to their own end pipes; the water line turns a corner and crosses the crude line | pipes join whatever is next to them; one fluid per system; pipe-to-ground faces its above-ground side | crossing on the surface (crude reaches the water's end); pipe-to-ground facing inward (joins the crude line) |
| drills-both-lanes | four electric drills on ore either side of a given belt, both lanes carrying ore at the end | a drill drops on the near lane of the belt in front of it | all four on one side; the south pair facing away |
| splitter-merge | iron and copper ore from two belts into one, by a splitter, both into the end chest | a splitter's two inputs and outputs, its 2-tile footprint | side-loading instead (only the splitter check fails); splitter facing back |
| splitter-split | one belt into two, both end chests getting ore | the same, splitting | one route only; the input on the wrong half of the splitter |
| red-science | an assembling machine making red science from a copper plate belt and a gear belt, output to a belt and chest | recipe on placement; inserters into and out of a machine | no recipe; gear inserter facing the wrong way; output inserter reversed |

New in the grader for these: infinity pipes as fluid sources (`fluid` on a given entity), a `recipe` on placements
(refused if the machine can't make it), and the checks `fluid_in` (only that fluid, at least so much), `lanes_filled`
(both lanes carry the item) and `placed` (at least one of an entity in the area, so a splitter task can't be passed
by side-loading). All recipes are unlocked. The views show fluids, pipe-to-ground facing, recipes and machine
inputs and outputs, and alert on missing ingredients and no recipe; the rules (stated only with `--rules stated`)
gain lines on pipes and assemblers. View version `alerts-2-lanes-fluids`.

Opus 5.5 one shot, grid, no rules, x3: 15/15, 10–17 s and about $0.035 an attempt (row 20261128T133701). Every
new task is solvable from the first view, without looking.
Qwen Flash-Next with notes, looping: 14/15 on the new tasks (see the section on all 13 tasks below).

Each task has variants so a model can't pass by remembering one layout; see "Variants" below. Variants with a
different distance or obstacle come later; for RL, a generated training set is kept apart from the hand-made
evaluation set.

### Third task set: miners (2026-12-01)

Ore patches are irregular, so drill placement needs fitting to each patch, even from a blueprint. These tasks
are mostly spatial. The model places everything: the electric mining drills, the poles that power them, and the
belt the ore leaves on. Only the power source and one end belt are given. The end belt lies several tiles past
the patch and fixes the direction the ore must flow; a belt that loops round the patch to get there is fine.
When the area has run, the belt must be full on both lanes from the edge of the patch to that end. Out of
scope: lane balancing, chests, and mixed ore.

| id | goal | the rule it tests | wrong solutions (what they fail) |
|---|---|---|---|
| miners-2 | ≥2 drills on an 11×11 patch whose north lobe lies east and south lobe west; belt 11 tiles past it | a drill drops on the near lane; drills need ore under them, power and a belt where they drop | both drills on one side; the belt stopping at the patch; no poles; a drill past the patch (refused: no ore in its mining area); a drill facing away; the belt running west. One that loops the belt west and round the south lobe passes |
| miners-4 | ≥4 drills on an 18×11 patch with ragged edges and a bay | the same, with poles to place between or beside drill rows | three drills; all four on one side; one drill out of the poles' reach |
| miners-cover | the same patch, ≥80% of its ore tiles within some drill's mining area | coverage: a drill reaches 2 tiles past its own body, so one belt with drills each side reaches 9 rows | the four-drill build (61%); the reference, 10 drills with small poles in 1-tile gaps, covers 94% |

New in the grader:
- **`map` and `origin` on a resource:** rows of text, `#` for ore. Each run of ore in a row becomes a rectangle,
  so the existing setup and the mirror and shift variants work unchanged.
- **A mining drill with no ore in its mining area is refused,** as the game refuses it. The grader's placement
  check is the script one, which allows it, so drills also get the game's manual check.
- **`drills_feed`:** every mining drill in the area has power and a belt where it drops, and there are at least
  `at_least` of them. It lists each bad drill and why.
- **`belt_full`:** from `at`, walk upstream `tiles` belts, through corners, and require each to be full on both
  lanes. A lane counts as full when nothing more fits at its back (`can_insert_at_back`); a stopped yellow belt
  holds 4 items a lane, 5 and 2 on a corner. It reports how many were full and the first that wasn't.
- **`ore_covered`:** the share of the area's ore tiles inside some drill's mining area.

`ticks` is 12000 for miners-2 and 9000 for the other two: long enough for the drills to back the belt up. That is
the grading run after submit, at the grader's 60x speed, a few seconds each. A look stays 30 game seconds, so the
model sees the ore start to flow, not the full belt. No prompt or view changed.

### Fourth task set: splitters (2026-12-03)

The two splitter tasks above are one splitter each, and "spreads the items, doesn't sort" was all the rules said.
This set covers what splitters are used for in a real build: splitting a belt several ways, merging several
belts, sorting with a filter, and getting one lane's items onto both lanes.

| id | goal | the rule it tests | wrong solutions (what they fail) |
|---|---|---|---|
| splitter-split-4 | one belt of iron ore to four chests at y 1.5, 5.5, 9.5, 13.5; 3 splitters | a tree of splitters: each output feeds the next splitter's input half | two splitters (the fourth chest gets nothing); the last splitter facing back |
| splitter-merge-4 | iron, copper, coal and stone from four belts into one, all four reaching the end chest | merging by splitters; a splitter takes its two inputs in turn | side-loaded into one line (two ores never arrive, and too few splitters); the last splitter facing back |
| splitter-filter | iron ore on one lane, copper on the other; only iron to the top chest, only copper to the bottom one | a filter sends its item to the priority side and the rest to the other; left and right are seen facing the splitter's way | no filter (both chests get both); the filter on the wrong side; a filter with no side (refused). Filtering copper to the right passes |
| splitter-both-lanes | iron ore on one lane; iron on both lanes of the end belt | split, then side-load one output back onto the lane that's empty | side-loading onto the lane that already has ore; two outputs never joined; no splitter |

Findings from writing the fixtures:
- **A filterless splitter can sort by luck.** Iron and copper dropped alternately on one lane split exactly into
  iron one way and copper the other, so the no-filter fixture passed. The ores now come on separate lanes, which a
  plain splitter spreads to both sides.
- **Side-loading can starve.** A side-loaded belt waits for a gap in the lane it joins. Once the end of the line
  backs up there are no gaps, and in the fixture's side-loaded merge two of the four ores never arrived. That
  depends on the layout: Flash-Next built two side-loaded merges that got all four ores to the chest, so the
  `placed` check is what fails a merge without splitters.

New in the grader:
- **Placement fields `output_priority` (left or right) and `filter` (an item name) for splitters.** A filter
  needs a side, as in the game's GUI. Placing the splitter again replaces it with the new settings. The view shows
  them ("filter iron-ore to its left output, everything else to the other"); a mirror variant swaps the side.
- **`items_in` takes `at_most`,** for "only iron in this chest".
- **The rules line on splitters now says** that they keep lanes and what a priority and a filter do. The
  conventions explain left and right on a splitter, and the place tool's schema lists the two fields. This
  changes the prompt hash for every task (VIEW_VERSION `alerts-2-lanes-fluids-long-splitters`).

### Variants (2026-11-28)

`task~op` loads a task transformed (task.py `transform`); ops compose (`belt-turn~mx~my` is the task turned half
round):

| op | what changes |
|---|---|
| `mx` | mirrored left-right across the area's centre: positions, directions east/west, the words left/right and east/west in the goal and title |
| `my` | mirrored top-bottom: likewise north/south, top/bottom |
| `shift` | the whole task, area included, moved by (+23, +11): every coordinate the model reads or writes is new |

Everything with a position is transformed: given entities, resources, obstacles, the checks' `at`, the
fixtures' placements and lines (a line gets an explicit direction, so a one-tile line turns with it), and
coordinates written in the goal as `(x,y)`, `x=` and `y=`. A check naming a lane swaps it under a mirror.

The fixtures run in every variant (`check_tasks.py`, 52 tasks in ~90 s before the miners; 64 in ~7 min with them, 80 with the splitter set), which tests the transform against the
game. The game is not mirror-symmetric in two places it found:

- The burner mining drill drops off its centre line, so a single mirror puts its drop a row away from the
  inserter's pickup: mirrored belt-straight needs a corner, not a straight line (`mx~my` is straight again).
- An inserter dropping onto a belt from behind always uses the belt's right lane, which a mirror doesn't flip.
  Mirrored, splitter-merge's side-loading fixture ends with the two ores on separate lanes and the end inserter
  takes only copper, so it fails on the iron check too, not only on the splitter.

Where the game differs, a fixture states its result per variant (`variant = { mx = { fails_on = [...] } }`, or
`[solutions.variant.mx]` with its own lines, written in the variant's coordinates). The mirrored variants are
therefore not always the same puzzle: they also test reading where a machine actually drops.

`run.py --variants mx,my,shift` (or `all`) runs each task followed by its variants; rows record `base` and
`variant`.

## What carries over from the play harness

- Direction and lane conventions, and the wording of placement errors (scripts/building.py).
- Belt tracing (scripts/belt_trace.py) and the port check (scripts/port_check.py) as the basis for `look` and
  the lane checks.
- The rendering code for the picture view.
- The playbook templates: real Nilaus ports and blocks give later, harder tasks ("feed this smelting block").

The play world, the gateway and the sessions stay as they are. They become the full-game test, run once a model
does well on the tasks.

## Order of work

1. The grader: instance management, task loading, applying placements, checks. Each task's reference and wrong
   solutions as its tests.
2. The 8 tasks with reference and wrong solutions; the JSON and grid views.
3. The runner in one-shot mode; a first run of GLM with the JSON and grid views.
4. Loop mode, then the picture view.
5. The report, then other models (local Qwen, Inkling 2, Sonnet as a reference).

## Decisions (2026-11-26)

- **Where:** `spatial/` in this repo.
- **Loop mode:** the harness loop and a model's own internal loop are different modes and recorded apart. The
  harness loop starts at 3 loops.
- **Rules in the prompt: both variants.** `rules=stated` (the prompt lists the mechanics the tasks touch) and
  `rules=none` (it doesn't). Two more to come:
  - `rules=lookup`: a tool the model can call to look up a mechanic, instead of having it in the prompt.
  - **Discovery:** in the harness loop the game itself answers. With `rules=none`, a model can place an inserter,
    `look`, see which way the items went, and correct it. Against a live game a model should be able to work the
    rules out; the harness loop with no rules measures that.
- **Entities:** base game only. The grader instance runs without Space Age; the tasks use base entities
  (belts, undergrounds, splitters, inserters, burner and electric drills, stone furnaces, chests, poles).

## Open questions
- **The mechanics lookup tool:** what it answers (a fixed rules sheet by topic, or the game's own prototype data:
  reach, supply area, underground length), and whether to add it after the first runs.
- **Notes as a rules variant** (`rules=notes`): after each task the model writes down what it learned, and its own
  notes come with the next task (the play sessions' lessons, in small). Tests whether a rule the model worked out
  itself carries over better than one stated for it. (User, 2026-11-26: a fresh agent can work mechanics out by
  looking, but over a long session forgets them, or writes them down and looks them up, which is what stating the
  rules does.)

## First results (2026-11-26, GLM Flash, medium effort)

One shot, 3 repeats per task: grid/no rules 17/24, grid/rules 15/24, JSON/no rules 15/24, JSON/rules 14/24.
Harness loop with 3 looks, no rules: grid 17/24, JSON 16/24. Every combination passes the single placements
(an inserter's direction, a port's entrance, an underground pair, a pole layout) and fails side-loading.

- **Stating the rules doesn't help.** With them, GLM knew coal has to side-load from the south and still failed:
  the geometry was wrong. Its limit is carrying out a layout, not knowing the mechanic.
- **The commonest error:** a corner tile left facing the old direction, so items stop at the corner.
- **Looking teaches the mechanic.** In a loop with no rules stated, after one look GLM said "a side-load from the
  north lands on the near (left) lane; I need coal to enter from the south", then spent its other looks on
  corner mistakes and submitted a broken layout blind. Hence 6 looks, and placing over your own entity replaces
  it (a wrong-way belt took a remove and a place before).

## Alert summary (2026-11-27, harness loop, 6 looks, no rules, x3)

| model | grid | JSON | before alerts (grid / JSON) |
|---|---|---|---|
| GLM Flash | 18/24 | 20/24 | 15 / 15 |
| local Qwen Flash-Next | 21/24 | 20/24 | (no loop run before; one shot 14 / 13) |

- Power-drills, the task GLM misread without alerts, now passes 3/3 in every run.
- Side-loading is still the wall: GLM 2/3 and 1/3, Qwen 1/3 and 0/3, almost always using every look. Lane
  mistakes raise no alert, so the summary can't help there.
- Two items to two ports went 1/3 and 0/3 for GLM before; now GLM 0/3 and 1/3, Qwen 2/3 and 3/3.
- Three repeats per task: a single-task change of one run is within noise.

## Lane contents (2026-11-27, harness loop, 6 looks, no rules, x3)

Every view adds the belt ends (what arrives on each lane, noting an inserter that picks up there) and a mixed-lane
alert where the mixing starts. View version `alerts-2-lanes`.

| model | grid | JSON | alerts only (grid / JSON) |
|---|---|---|---|
| GLM Flash | 17/24 | 17/24 | 18 / 20 |
| local Qwen Flash-Next | 22/24 | 22/24 | 21 / 20 |

- Side-loading: Qwen 2/3 and 1/3 (was 1/3 and 0/3); GLM 0/3 and 0/3 (was 2/3 and 1/3).
- Two items to two ports: Qwen 3/3 and 3/3; GLM 0/3 and 0/3.
- GLM reads the lanes right ("coal landed on the left lane via the north-side feed; I need to feed from the
  south") and then overbuilds past the belt end, so iron leaks into its coal loop. That contamination stays in the
  look world (the graded world is fresh), and GLM spends its remaining looks on it. GLM's grid run also lost one
  side-loading attempt to a crash on a malformed `remove` (fixed in f89f8e1, after that run started).
- Qwen's side-loading passes are slow: 14 to 18 minutes and up to 30 turns each.
- Three repeats per task: the GLM drop (−1, −3) and the Qwen rise (+1, +2) are each within noise by task.

## Replays (2026-11-27)

`spatial/replay.py` re-runs a recorded attempt's calls on a grader of its own (port 34299). The grader is
deterministic, so the replay rebuilds what the model saw; every result and look is compared with the record, and
a difference is flagged (it would mean the code changed since the run).

- `watch`: binds on all interfaces and waits for a player. You join with the client (mods off; the grader is the
  base game, 2.1.24), become a spectator on the attempt's surface, and see each call land with the model's words in
  chat. The game holds still between calls (`--step`), and each look runs its 30 game seconds at normal speed. Then
  the final placements are rebuilt on a fresh surface and graded, as `run.py` does. `--live` lets the game run
  during the holds too, in case a paused game won't let you join or move.
- `export`: a self-contained page: the area drawn after every call (looks in 5-second frames), new entities
  outlined, alerts ringed, inserters drawn pickup to drop, lane contents as dots; beside it what the model said and
  thought, the call, what came back, and the text it was shown. Hover for an entity's details.

### From stepping through the replays

- Qwen's grid side-loading pass (`m5cave…090517…--sideload-lane-1`) took 29 turns, and its thinking shows wrong
  starting assumptions ("items placed on belt by inserter go into whichever lane has space"). It works out the
  mechanic from what it sees ("items dropped onto a belt go to the far lane"), then re-derives the same thing and how
  a corner turns again on its last turns, inside the same attempt. Even within one attempt's context, what it
  learned doesn't stick. This is the in-attempt version of the long-session forgetting in the play harness, and
  the reason to compare a run with the rules stated (queued 2026-11-27: Qwen, loop, rules stated, x3).

## Rules stated in the loop (2026-11-27, Qwen Flash-Next, 6 looks, lanes view, x3)

m5cave dropped off the network partway through the first runs (16 attempts failed on "No route to host"); those
task/view pairs were rerun and the rows combined (grid: 170124 + 182753; JSON: 172126 + 190906). `run.py` now waits
up to ~10 minutes for a host that drops out, and fails at once on an HTTP error the server answers with.

| Qwen, loop + alerts + lanes | grid | JSON | side-loading (grid / JSON) |
|---|---|---|---|
| no rules | 22/24 | 22/24 | 2/3, 1/3 |
| rules stated | 22/24 | 21/24 | 2/3, 1/3 |

- In the loop, stating the rules changes nothing for Qwen (in one shot it took Qwen from 14 to 20). Looking
  already teaches what the rules say.
- What changes is the thinking. With the rules, Qwen quotes them from turn 1 ("near lane", "far lane") instead of
  guessing, but re-checks them nearly every turn and still mixes up which side is near and which lane that is
  ("from the north side … the near lane — the north lane = right lane (looking east, right = south)"). The wall
  moves from knowing the mechanic to applying it to coordinates.
- One grid side-loading pass took 4 turns and 112 s (`…182753…--sideload-lane-2`); the others took 20 and more.

## Raon-1-nano (2026-11-27, KRAFTON, 3B, Q8_0 on fran's llama.cpp)

A small model tuned for following instructions. 0 of 6 in the harness loop (belt-straight and belt-turn, stopped
there) and 0 of 8 in one shot (grid, no rules).

- Belt-straight in one shot: about 31,000 characters of thinking, then one belt on the drill's output tile. It
  reasons that a single belt pointing east carries the ore ("items flow east from belt tile"); a belt line as a
  chain of tiles never comes up. In the loop it does the same, sees "output full" and the ore on the ground, and
  submits.
- 6 of the 8 one-shot answers ran out at the 16,384-token limit while still thinking, so they placed nothing.
- Speed: 5 to 19 minutes per loop attempt, about 7,000 thinking tokens a turn.

## A reset tool in the loop (2026-11-27, GLM Flash, 6 looks, lanes view, x3)

`reset` puts the same placements on a fresh surface: no items on belts, the ground or in machines, the given
entities as at the start, no game time and no look used. Rows 212231 (grid) and 214146 (JSON).

| GLM, loop, 6 looks | grid | JSON | side-loading (both) |
|---|---|---|---|
| alerts | 18/24 | 20/24 | 3 of 6 |
| alerts + lanes | 17/24 | 17/24 | 0 of 6 |
| alerts + lanes + reset | 17/24 | 16/24 | 0 of 6 |

- GLM found the tool and used it for the right reason ("Leftover mixed items are stuck at the belt end, blocking
  the coal merge. Let me reset items and check again", sideload-lane-2, grid, turn 10): 6 resets across the
  side-loading attempts, one each on belt-turn and two-items.
- On a clean surface it builds the same coal route that loops back into itself, so the mixing comes straight back.
  Leftover ore was not what cost GLM side-loading; its layouts were. Port-underground on JSON fell from 3/3 to 1/3,
  within noise at three repeats.

## Claude one shot (2026-11-27, Sonnet 5.5 and Opus 5.5, adaptive thinking, no rules, x3)

Through the Anthropic SDK (`claude_model.py`), one shot only: no loop, no looks. Rows 213718 and 214006 (Sonnet),
214249 and 214732 (Opus). About $2.07 in all.

| One shot, no rules | grid | JSON | per attempt | cost (48 attempts) |
|---|---|---|---|---|
| Qwen Flash-Next (for comparison) | 14/24 | 13/24 | minutes | local |
| Sonnet 5.5 | 21/24 | 21/24 | ~7 s | ~$0.59 |
| Opus 5.5 | 24/24 | 24/24 | ~12 s | ~$1.48 |

- With no look and no rules, Opus passes everything, and Sonnet comes within one of Qwen's looping score (22) in
  seconds instead of minutes.
- Sonnet's six misses are all side-loading and two-items. Its reasoning names the mechanic correctly ("An inserter
  places items on the lane farthest from itself … coal has to go on the right (south) lane"); the route it then
  writes doesn't deliver the coal there. Execution, not understanding.

## LFM3 (2026-11-27, Liquid lfm-3-1.7b via OpenRouter)

0 of 24 in one shot (grid) and 0 of 8 in the loop (grid).

- One shot: every answer used all 8,192 output tokens on thinking and placed nothing.
- Loop: it drives the tools (look, place, remove, reset, submit) but doesn't build a line. In belt-straight it
  puts one belt beside the drill and one beside the chest, never the tiles between, then removes and re-places the far
  one. Most attempts run to 30 turns.
- So far neither small "decision" model (Raon, LFM3) carries a belt across a gap of tiles.

## What the loop keeps between turns (first run, before the harness fixes below; 2026-11-28, Qwen Flash-Next, grid, 6 looks, lanes view, x5)

The harness has been sending back only the model's reply text and tool calls; the thinking was logged but dropped,
and Qwen leaves the text empty on most turns. `run.py --memory`: `none` (as before), `thinking` (each earlier turn's
thinking sent back as plain text at the front of its reply), `notes` (as `none`, but told the thinking is dropped and
asked to start each reply with a "Notes:" line it rewrites in full). The three arms ran at once on three graders.
Rows 20261128T042631-…-grid-loop-none{,-mem-thinking,-mem-notes}.

| Qwen, loop | side-loading | two-items | side-loading: turns / output tokens / minutes (mean) | turns re-discussing the lane rule |
|---|---|---|---|---|
| none | 4/5 | 5/5 | 23 / 75k / 21 | 51% |
| notes | 3/5 | 5/5 | 17 / 28k / 10 | 51% |
| thinking | 5/5 | 5/5 | 17 / 29k / 10 | 29% |

("Re-discussing": the turn's thinking mentions a near/far lane or side-loading; side-loading attempts only.)

- It was the harness. With its own thinking in front of it, Qwen stops re-deriving the lane rule on most turns,
  thinks half as much a turn (about 4,600 characters against 9,800), finishes side-loading in fewer turns and half
  the time, and passed all ten. In `none`, two of the side-loading passes came on the 30th and last turn.
- Notes save the same time but not the re-deriving: Qwen writes good notes (coordinates, plan, what to check) but
  still re-argues the rule from scratch in its thinking, and passed fewer side-loading attempts (3/5, noise at 5).
- The cost is context: the thinking arm's prompts run 190k–460k tokens per side-loading attempt, against
  90k–350k. Keeping only the last few turns' thinking, or trimming it, is the next thing to try before a long session.

## Harness fixes (2026-11-28, from a code review and the thinking-arm runs)

Every loop score before commit aed6fc1 is affected by the first of these, mostly Qwen's; the memory comparison
above is being rerun on the fixed harness.

- **Silent no-op calls.** A `place` without its `"placements"` list (Qwen often sends one bare placement, position
  as a string) became an empty list and came back `[]` with no error; the model believed it had placed something.
  162+ such calls in 47 attempts, in every Qwen loop run, and in every failure of the memory and thinking-arm runs
  (both notes side-loading failures, the grid thinking side-loading failure, the JSON thinking inserter-feed
  failure, where Qwen "placed" the right inserter six times, then submitted an empty area). Now an error with the
  shape it wants. Arguments that aren't an object (`[]`, `null`, bad JSON) and list-valued names, directions or
  types are error results too, never an exception that ends the attempt.
- **Allowance spent on refused placements.** A batch reserved the allowance before the game ruled on each placement,
  so a valid placement after a refused one could be turned away as over budget, and the same placements sent one by
  one gave a different result. `place` now goes one at a time, as a player would.
- **Outages counted as failures.** An attempt that ends in an exception (model host, grader) is now recorded with
  `passed: null` and the tokens used so far, isn't counted in the score line, and makes `run.py` exit non-zero.
  Surfaces are closed however an attempt ends.
- **The grader's own test checks causes.** Each wrong solution states the checks it must fail (`fails_on`), and any
  solution placing with errors is wrong unless it says how many; before, any failure counted as the right one.
  `tests/test_spatial.py` covers the validation, the allowance (both tests fail on the old code), recovery in the
  loop, an outage, and runs `check_tasks.py`.
- Replays answer calls as `run.py` does now, so a record from before the fix shows its silent calls as mismatches.

## What the loop keeps between turns, rerun on the fixed harness (2026-11-28, Qwen Flash-Next, grid, x5)

The same three arms after the fixes above (commit e26c510), run at once on three graders. Rows
20261128T103750-…-grid-loop-none{,-mem-thinking,-mem-notes}.

| Qwen, loop | side-loading | two-items | side-loading: turns / output tokens / minutes (mean) | turns re-discussing the lane rule | thinking per turn |
|---|---|---|---|---|---|
| none | 1/5 | 5/5 | 25 / 92k / 23 | 63% | 11,700 chars |
| notes | 5/5 | 5/5 | 14 / 35k / 12 | 37% | 7,000 chars |
| thinking | 5/5 | 5/5 | 16 / 28k / 10 | 29% | 4,900 chars |

- The finding holds and gets sharper: what the loop drops between turns is what keeps Qwen rediscovering the
  mechanics. Either way of carrying it over takes side-loading from 1/5 to 5/5 and halves the time.
- With the silent calls gone, notes do as well as the thinking: the first run's two notes failures were the bug.
  Notes cut the re-arguing less (37% of turns against 29%) but cost far less context: side-loading prompts of
  50k–180k tokens, against 190k–620k with the thinking sent back.
- The baseline fell from 4/5 to 1/5 side-loading; three of its four failures ran to 25–30 turns. Over both runs it
  is 5/10, against 10/10 thinking and 8/10 notes (both notes failures in the first run had the silent calls).
- One malformed `place` per arm in side-loading, each corrected on the next turn.
- Notes are the cheaper default for long play sessions; the thinking arm is the upper bound.

## All 13 tasks with notes (2026-11-28, Qwen Flash-Next, grid, loop, 6 looks, notes, x3)

The notes arm as the default, over both task sets, on the current prompt (hash cab9c195eee0). Two graders at once;
rows 20261128T164800 (underground-obstacle and the five new tasks) and 20261128T171732 (the other seven). A first
launch was lost to a network outage: all of its attempts came back as errors, not failures, as intended, and were
deleted. The second launch started both halves in the same second and they collided on the run id; run ids now
get a `-2` suffix when taken.

| task | passed | turns | malformed or refused calls | minutes (max) |
|---|---|---|---|---|
| belt-straight, inserter-feed | 6/6 | 3 each | 0 | 0.3 |
| belt-turn | 3/3 | 3, 6, 4 | 0 | 0.6 |
| port-underground | 3/3 | 8, 3, 3 | 0 | 0.5 |
| power-drills | 3/3 | 3, 3, 4 | 2 in one | 0.5 |
| sideload-lane | 3/3 | 17, 20, 25 | 1–3 each | 11 |
| two-items-two-ports | 3/3 | 19, 3, 3 | 0 | 5.6 |
| underground-obstacle | 3/3 | 3, 3, 6 | 0 | 1.0 |
| pipe-cross | 3/3 | 11, 3, 3 | 1 in one | 2.6 |
| drills-both-lanes | 3/3 | 3 each | 0 | 0.5 |
| splitter-merge | 2/3 | 9, 16, 11 | 6 in the failure | 4.7 |
| splitter-split | 3/3 | 8, 5, 7 | 1 in one | 1.8 |
| red-science | 3/3 | 3, 3, 16 | 1 in one | 3.1 |

- 38/39. The new tasks are mostly easy for Qwen: drills-both-lanes and red-science pass from the first view in 5 of
  6, and pipe-cross in 2 of 3.
- The splitters are the hard part: every splitter attempt needed 5–16 turns. The one failure (splitter-merge#1)
  placed the splitter, then turned its top output south into the bottom output, a side-load that mixes the lanes;
  1 iron reached the chest in the window. It also sent three `place` calls without the list, each answered with
  the error, and two refused placements (no splitter left; an underground belt not allowed).
- Side-loading with notes: 3/3 again (8/8 on the fixed harness), at 17–25 turns, slower than the 14-turn mean of
  the memory rerun.
- Every failure and slow attempt here is a model failure; none came from the harness.

## The final exam: green science from plates (task green-science, 2026-11-28)

Proposed 2026-11-27: build logistic (green) science from an inbound supply of iron and copper plates. A handful of
assemblers feed other assemblers, which is where the play sessions broke down (sa-2 and the green-science stall in
docs/timeline.md).

The chain (base game): copper cable (copper plate, makes 2), electronic circuit (iron plate + 3 cable), iron gear
(2 iron plate), inserter (circuit + gear + iron plate), transport belt (gear + iron plate, makes 2), logistic
science pack (inserter + transport belt). Six recipes; gears feed two of them.

The task, as built:
- Area 26x20. One plate belt runs up the left side and along the top (y=2.5): iron on one lane, copper on the
  other, both dropped from the belt's sides so the lanes stay split in the mirrored variants too. Four iron and
  two copper sources (about 3.3 iron and 1.7 copper a second), so the supply doesn't limit the factory.
- The packs go into a given chest at (24.5,13.5) through its given inserter, which picks up from (22.5,13.5).
- Two substations power the whole area. The goal states the six recipes.
- Allowed: 8 assembling-machine-1, 20 inserters, 6 long-handed inserters, 40 belts, 4 underground belts.
- 3 minutes of game time (10800 ticks).
- A pass is at least 3 packs in the chest.
- Partial credit: one `made` check per item (cable, circuit, gear, inserter, belt, pack), read from the surface's
  production statistics, marked `credit = true`. They are reported (`credit 4/6`) but not needed to pass, and
  check_tasks leaves them out of `fails_on`; a fixture can state its credit (`credit = 6`).

The reference is six machines in a square, all by direct insertion; the gear machine feeds both the inserter and the
belt machines. It delivers 12 packs in the 3 minutes (72 cable, 21 circuits, 35 gears, 18 inserters, 24 belts,
13 packs made). The wrong solutions:

| fixture | what's wrong | credit |
|---|---|---|
| no-belts-for-the-packs | the gear inserter into the belt machine faces the wrong way | 4/6 |
| packs-not-delivered | the output belt stops a tile short of the chest's inserter | 6/6 |
| wrong-final-recipe | the last machine makes red science | 5/6 |

All pass check_tasks in all four variants. New with it:
- the `made` check and partial credit (`credit` on rows, in run.py's output);
- `L` for the long-handed inserter in the legend (view version `alerts-2-lanes-fluids-long`);
- a rules line on its reach.

A first Opus run (row 20261128T181600, 7/12) had one source of each plate. Every failure was the same: the belt
machine sat at the end of the plate belt, the machines upstream used up the iron (one inserter, about 0.8 a second),
and no belts were made, so no packs. That measured the supply, not the factory. Replayed with the four iron
sources, the failed layout delivers 12 packs.

Opus 5.5 one shot, grid, no rules, x3 on the task and each variant, with the four iron sources (row
20261128T184121): 12/12, all with 6/6 credit and no placement errors. 5k–20k output tokens, 45–190 s an attempt.
Ten deliver 12 packs, the most one pack machine makes in 3 minutes (12 s a pack); two built more than one pack
machine and deliver 33. No differences between the variants.


## The long Qwen run (2026-11-28, Qwen Flash-Next, grid, loop, 6 looks, notes, all variants, x3)

All 13 tasks with their mirrored (mx, my) and shifted copies, 3 attempts each: 168 attempts on three graders. Rows
20261128T190209, 20261128T190212 and 20261128T190215. 8.3M tokens in and 5.5M out; a mean of 6.8 turns an attempt.

| task | passed |
|---|---|
| the other 11 tasks | 132/132 |
| splitter-merge | 7/12 |
| green-science | 0/11 (1 ERROR), credit 0–2 of 6 |
| by variant: base / mx / my / shift | 38/41, 38/42, 37/42, 38/42 |

- 151/167, and one ERROR row (green-science#0: the connection to m5cave dropped after 21 turns; not scored).
- The variants make no difference to Qwen: 37–38 of 42 in every frame. Mirroring and shifting test whether a model
  learned the task or a picture of it; Qwen learned the task.
- sideload-lane 12/12, the task it failed most in earlier runs, at 8–18 turns and 5–24 minutes each.
- splitter-merge's five failures (items_in, base#2, mx#0, my#0, my#2, shift#1) spread over every frame, so this is
  the task, not a variant.
- green-science: every attempt used all 30 turns, at 45–69 minutes each. 7 of 11 made at least one intermediate,
  only ever the first-step ones: copper cable in 4, gear wheels in 4, both in 2 (my#1, shift#1). None made an
  electronic circuit, an inserter or a transport belt, so no attempt got as far as a pack. Opus one shot makes all
  six in every attempt.

## Inkling 2 Mini (2026-11-28, Thinking Machines, via OpenRouter, grid, loop, 6 looks, notes, all variants, x3)

The same protocol as the long Qwen run above (13 tasks x base/mx/my/shift x3 = 168 attempts), through otari as
`openrouter:thinkingmachines/inkling-2-mini`, medium reasoning effort. Rows 20261128T222429, 20261128T222431 and
20261128T222433, three graders at once; the Qwen column is the long Qwen run above. Otari first refused the model (402: no price, `require_pricing` on); it now
has $0.06/$0.24 per million in/out. 17.6M tokens in and 8.3M out, about $3 at that price; no ERROR rows.

| task | Inkling | Qwen Flash-Next (same protocol) |
|---|---|---|
| pipe-cross, drills-both-lanes, belt-turn, inserter-feed, port-underground, power-drills | 72/72 | 72/72 |
| underground-obstacle | 11/12 | 12/12 |
| splitter-merge | 9/12 | 7/12 |
| splitter-split | 9/12 | 12/12 |
| belt-straight | 8/12 | 12/12 |
| sideload-lane | 7/12 | 12/12 |
| two-items-two-ports | 5/12 | 12/12 |
| red-science | 0/12 | 12/12 |
| green-science | 0/12, credit 0/6 in all | 0/11, credit 0–2 of 6 |
| by variant: base / mx / my / shift | 31/42, 31/42, 30/42, 29/42 | |

- 121/168. A mean of 12.6 turns an attempt, twice Qwen's, and 48 of the 168 used all 30 turns.
- red-science 0/12: in no attempt is there an inserter taking from the assembler, so no pack ever leaves it. In 5
  of the 12 two inserters feed it; in the other 7 the inserters face the wrong way and move items belt to belt.
- belt-straight: the four failures are all variants (mx, my x2, shift). The belt runs the right way but misses
  the drill's drop tile or the chest by a tile, and nothing arrives; the model submitted each without looking at
  the result.
- two-items-two-ports: the first item reaches its lane (`lane_only` #1 passes); the second never arrives, and 6 of
  the 7 failures ran out of turns.
- sideload-lane: 7/12, all failures `lanes_split`, the old side-loading confusion.
- green-science: every attempt ran to 30 turns (one to 27) and made none of the six intermediates.
- The variants cost Inkling little more than the base (29–31 of 42 each): its failures are in the task, not the
  frame.

## Qwen3.5-9B and Granite 4.2 8B (2026-11-29, via OpenRouter, grid, loop, 6 looks, notes, all variants, x3)

The same protocol again, both at once on six graders: Qwen3.5-9B rows 20261129T102025, T102027 and T102029;
Granite rows T102031, T102033 and T102035 (the smoke attempts T101858 are kept apart). No ERROR rows.

| | Qwen3.5-9B | Granite 4.2 8B | Inkling 2 Mini |
|---|---|---|---|
| passed | 20/168 | 10/168 | 121/168 |
| base / mx / my / shift | 5, 1, 8, 6 of 42 | 5, 1, 0, 4 of 42 | 31, 31, 30, 29 |
| passing tasks | power-drills 8, belt-straight 7, inserter-feed 3, drills-both-lanes 2 | belt-straight 6, power-drills 3, inserter-feed 1 | |
| mean turns, looks | 15.1, 1.7 | 10.7, 1.5 | 12.6, 3.8 |
| refused placements an attempt | 34.4 | 13.2 | 1.4 |
| submitted | 133 | 164 | 145 |
| tokens in / out | 22.6M / 11.0M | 6.9M / 2.3M | 17.6M / 8.3M |

- Both fail even belt-turn and pipe-cross, which every earlier model passed 12/12. Below this size the harness
  measures the tool use, not the layout.
- Qwen3.5-9B keeps placing and rarely removes: its most common refusals are "no transport-belt left" (1250),
  placing on its own or a given entity (about 1300), and "no pipe left" (599). It looks at the result in fewer
  than 2 turns an attempt, so it doesn't see the belts it has already laid.
- Granite makes up entity names (`inserter2`, `belt1`, `splitter1`, `belt2`: 330 placements) and places the given
  entities again (electric-mining-drill 308, small-electric-pole 221, both given and not allowed), so most of its
  refusals are "not allowed here". It submits almost every attempt (164 of 168), usually without having looked.

## Qwen3.6-35B-A3B (2026-11-29, via OpenRouter, grid, loop, 6 looks, notes, all variants, x3)

The model the gothmud characters mostly run on, through otari as `openrouter:qwen/qwen3.6-35b-a3b`, medium effort,
the same protocol. Rows 20261129T165603, T165605 and T165607 (task groups A, B, C). 23.0M tokens in and 9.6M out
(9.0M of it reasoning), about $11 at $0.10/$0.89 per million; 13 hours of attempts; no ERROR rows.

| task | Qwen3.6-35B-A3B | Inkling 2 Mini | Qwen Flash-Next |
|---|---|---|---|
| drills-both-lanes, inserter-feed | 24/24 | 24/24 | 24/24 |
| port-underground | 11/12 | 12/12 | 12/12 |
| power-drills | 10/12 | 12/12 | 12/12 |
| belt-turn | 9/12 | 12/12 | 12/12 |
| belt-straight | 8/12 | 8/12 | 12/12 |
| pipe-cross | 6/12 | 12/12 | 12/12 |
| underground-obstacle | 6/12 | 11/12 | 12/12 |
| red-science | 3/12 | 0/12 | 12/12 |
| splitter-split | 2/12 | 9/12 | 12/12 |
| splitter-merge | 1/12 | 9/12 | 7/12 |
| sideload-lane | 1/12 | 7/12 | 12/12 |
| two-items-two-ports | 0/12 | 5/12 | 12/12 |
| green-science | 0/12 | 0/12 | 0/11 |
| passed | 81/168 | 121/168 | 151/167 |
| base / mx / my / shift | 17, 21, 23, 20 of 42 | 31, 31, 30, 29 | 38, 38, 37, 38 |

- 81/168, between the small models and Inkling. Mean 15.0 turns and 2.9 looks an attempt; 37 used all 30 turns.
- It submits wrong builds and says they work: 53 of its 87 failures were submitted, often with notes describing
  item flow it had not seen ("Items were observed traversing the entire path"). Its looks are too few to catch it.
- two-items-two-ports 0/12: in 9 of the 12 it lays two straight belts, each source to the port in its own row, which
  is the task's wrong fixture (the items must cross over). It reads the goal as "copper to the top port".
- belt-straight and underground-obstacle fail the same way: the last belt points at the inserter's pickup tile
  instead of being on it (a belt end doesn't drop items), and the model waits for them to "flow off the end".
- red-science 3/12 is better than Inkling's 0, but the splitters (3/24) and side-loading (1/12) are its weakest.
- No variant is much harder than the base (17–23 of 42).
- For gothmud: as a layout planner on this harness it trails Inkling, which costs a third as much; its weakness is
  checking its own work, not the tool calls (9.6 refused placements an attempt, mostly while rerouting).

Replays: two-items-two-ports~mx-1 (the straight lines), belt-straight~my-2 (the belt that points at the pickup
tile), underground-obstacle~shift-2 (the same at the end of a correct underground), red-science~mx-0 (a pass); all
rebuild exactly.

## Opus reference on the miners (2026-12-01, Opus 5.5, grid, loop, 6 looks, notes, x1)

3/3 (T222424, commit bcbb1f6), with no placement errors.

| task | drills | poles | belts | turns | looks | tokens in/out | ore covered |
|---|---|---|---|---|---|---|---|
| miners-2 | 6 | 2 medium | 19 | 9 | 5 | 96k / 4.6k | |
| miners-4 | 8 | 4 medium | 27 | 5 | 3 | 43k / 3.1k | |
| miners-cover | 12 | 7 medium | 29 | 3 | 1 | 21k / 3.8k | 94% (130 of 138), the reference's figure |

- **Opus filled the patch each time instead of placing the minimum** (6 drills where 2 would do, 8 where 4
  would). Every drill was on ore, powered and dropping on the belt. Its belt ran straight east along y=7.5, so it
  never needed a loop.
- **The first miners-2 layout would have passed.** Opus then moved the drills so each north and south pair drops
  on the same tile, one on each lane, and reset to watch it again. That was tidying, not a fix.
- **After two looks the belt backs up and the drills report "output full".** Opus read that as the belt filling,
  which is the goal. A weaker model may read it as a fault. That's worth watching when Flash-Next runs these.

## Flash-Next on the miners (2026-12-01, Qwen Flash-Next, grid, loop, 6 looks, notes, all variants, x3)

T223956, commit 48a6ef0. As graded then, 34/36; with the `belt_full` fix below, 35/36.

| task | passed | turns (median) | drills | placement errors | output tokens (median) | wall time (median) |
|---|---|---|---|---|---|---|
| miners-2 | 12/12 | 4–16 (10) | 3–6 | 13 | 40k | 6 min |
| miners-4 | 12/12 | 5–13 (10) | 4–8 | 33 | 46k | 7 min |
| miners-cover | 11/12 (10/12 as graded then) | 9–30 (15.5) | 8–14 | 51 | 115k | 17 min |

- **Fitting drills to an irregular patch is within Flash-Next's reach.** Every miners-2 and miners-4 attempt
  passed, in every variant. Like Opus, it usually placed more drills than the minimum.
- **Its coverage builds went beyond the reference.** Two placed drills one row further out, on a second belt line
  feeding the trunk. That reaches the row a single belt can't: 135 and 136 of 138 ore tiles, against 130 for the
  reference and for Opus.
- **The "output full" status didn't confuse it.** Its notes read it as the belt being saturated, which is the goal.
- **The one real failure** is miners-cover~my #0. It used all 30 turns on 5 tool calls; most turns were text with
  no tool call. It ended with 11 of 13 drills unpowered and nothing submitted. Its notes had two wrong beliefs: that
  a drill's footprint is its mining area, and that small poles can't stand next to drills.
- **A grader bug, now fixed.** miners-cover~my #1 joined two belt lines into the trunk side-on, one from each side,
  at a tile with no belt behind it. Side-loading fills only the front half of each lane on that tile, so the
  "nothing more fits at the back" test could never pass there, though every tile after it was full on both lanes.
  `belt_full` now treats such a tile as the start of the belt:
  - it counts as full when both lanes hold at least 2 items;
  - the walk stops there and passes;
  - its result says `from_the_side`.

  Regraded, that attempt passes. Its build, mirrored back to the base layout, is now a passing fixture,
  two-belts-joined-side-on in miners-cover. The other fixtures still fail as stated.
- **Cost:** miners-cover takes the longest, with a median of 17 minutes and 115k output tokens an attempt.
  Placement errors are mostly drills overlapping drills or belts, and the model fixes them in the next call.

So the miners are in reach for Flash-Next, unlike the multi-body workshop levels. Harder versions would need
obstacles in the patch, a patch too tall for one belt, or a second ore. The splitter task from the earlier
spatial set is where it struggled before; a city-block miner build would need that next.

## Opus reference on the splitters (2026-12-03, Opus 5.5, grid, loop, 6 looks, notes, x1)

4/4 (T115730): splitter-split-4, splitter-merge-4, splitter-filter and splitter-both-lanes. Each took one place
call, one look and no placement errors, in 18-32 s. The builds are real: the filter task set an iron filter to
the left output, and each tree used 3 splitters. The new placement fields work.

## Flash-Next on the splitters (2026-12-03, Qwen Flash-Next, grid, loop, 6 looks, notes, all variants, x3)

The four new tasks and the two older ones (T115927). 58/72 as graded then; 62/72 after the grading-run fix below.

| task | as graded | at 5400 ticks | earlier (2026-11-28) |
|---|---|---|---|
| splitter-filter | 12/12 | 12/12 | new |
| splitter-split | 12/12 | 12/12 | 12/12 |
| splitter-merge | 10/12 | 12/12 | 9/12 |
| splitter-split-4 | 11/12 | 11/12 | new |
| splitter-both-lanes | 8/12 | 10/12 | new |
| splitter-merge-4 | 5/12 | 5/12 | new |

**The grading run was too short.** A look runs 30 s on the same surface, so after a few looks a build has had
minutes. The grade rebuilds from scratch and ran only the task's `ticks`. Two both-lanes builds filled both
lanes by 3600 ticks against 2400 graded. Two splitter-merge builds had 1 ore of 2 at 1800 ticks and pass with
more. All six splitter tasks now run 5400 ticks (90 s, a few seconds at 60x). Every fixture still gives its
stated result. Regraded, exactly those four attempts flip to pass, and no pass turns into a fail. Every other
failure also fails at 9000 ticks.

What it gets right and wrong:
- **Filters: 12/12.** The field and "left as seen facing the splitter's way" were enough, with no rules text
  (this run uses `rules none`).
- **merge-4 is the hard one.** Of the 7 failures:
  - 2 got all four ores to the chest by side-loading, with no splitters. They ignored "Using splitters", so they
    fail the `placed` check only.
  - 4 had ores never arriving, three of them with too few splitters as well. One of the four side-loaded
    everything and lost two ores, as in the fixture. One used up all 30 turns (41 min), another 25 (19 min).
  - 1 got three of the four ores to the chest.
- **both-lanes, the 2 real failures:**
  - One build's last look showed 4/4, but the left-lane ore was left over from an earlier layout (nothing takes
    ore off the end). It didn't reset after rebuilding. Its final join had nothing coming in from behind, which
    makes it a corner, and a corner keeps the ore's lane, so all the ore stayed on one lane.
    Since 2026-12-10 the conventions say items from an earlier layout stay until a reset, and `reset`'s
    description says to use it after changing the layout (VIEW_VERSION `...-splitters-leftovers`, a new prompt
    hash).
  - The other's last look showed the right lane empty, and it submitted claiming both lanes were full.
- **split-4:** one attempt used up all 30 turns with nothing reaching any chest.


## Qwen4-35B-A3B against Qwen3.6 (2026-12-04, `qwen4-hosted` via otari, grid, loop, 6 looks, notes, all variants, x3)

Qwen4 35B-A3B shares Flash-Next's architecture. This run uses 8 of the 13 tasks Qwen3.6-35B-A3B ran on 2026-11-29:
its weakest ones, plus belt-straight. Results are in rows 20261204T123846, T123851 and T123856, with no ERROR rows.

| task | Qwen4 | Qwen3.6 | Flash-Next |
|---|---|---|---|
| pipe-cross | 12/12 | 6/12 | 12/12 |
| underground-obstacle | 12/12 | 6/12 | 12/12 |
| belt-straight | 11/12 | 8/12 | 12/12 |
| red-science | 8/12 | 3/12 | 12/12 |
| two-items-two-ports | 6/12 | 0/12 | 12/12 |
| sideload-lane | 6/12 | 1/12 | 12/12 |
| splitter-merge | 5/12 | 1/12 | 7/12 (12/12 on 2026-12-03) |
| splitter-split | 1/12 | 2/12 | 12/12 |
| passed | 61/96 | 27/96 | |

|  | Qwen4 | Qwen3.6 (same 8 tasks) |
|---|---|---|
| mean turns, looks | 11.0, 3.0 | 18.0, 3.3 |
| used all 30 turns | 7 | 28 |
| failures it submitted | 29 of 35 | 44 of 69 |
| tokens in / out | 8.0M / 1.5M | 16.4M / 7.0M |
| hours of attempts | 3.6 | 9.7 |
| about | $2 | $8 |

- **More than twice the passes, at a quarter of the cost.** It's also faster and uses fewer turns.
- **It still submits wrong builds.** 29 of its 35 failures were submitted. In two-items-two-ports it lays the
  two straight rows that 3.6 did, and submits after its own look shows each port getting the wrong item.
- **splitter-split, 1/12, is its one weak spot.** Most failures have branches that don't connect to the
  splitter's outputs. In 3 it set `output_priority: left` on a plain split: everything goes to the priority
  side, which the end inserter keeps from backing up, so the other chest gets nothing. That field and its
  one-line mention in the conventions were added on 2026-12-03, so 3.6 never had the option. The prompt
  otherwise matches 3.6's run apart from that line and the tool field.
- **The longer grading run doesn't favor Qwen4.** splitter-merge and splitter-split now grade over 5400 ticks
  instead of 1800. Regraded at 5400, none of 3.6's 21 failed splitter builds pass.
- No variant is harder than another (15, 16, 15, 15 of 24).

Replays (`spatial/replays/`; all four rebuild exactly):
- **two-items-two-ports~shift-1, fail:** the two straight rows in one place call, then one look that shows each
  port getting the wrong item. It submits 12 s in.
- **sideload-lane~shift-2, pass:** 6 looks and 22 turns to find the side-load, the task where 3.6 went 1/12.
- **splitter-split~mx-0, fail:** a splitter with `output_priority: left`. The left chest fills and the right gets
  nothing, and its notes explain priority as overflow.
- **red-science~mx-0, pass:** 4 turns and 12 s, the same attempt as 3.6's red-science replay.

## Qwen4 on axel on the splitters (2026-12-10, `axel-qwen4`, vLLM FP8, grid, loop, 6 looks, notes, all variants, x3)

The six splitter tasks after the leftover-items note (a new prompt hash), run T225143, effort low. 15/72, against
Flash-Next's 62/72 on the old prompt.

| task | axel Qwen4 | Flash-Next | median attempt |
|---|---|---|---|
| splitter-both-lanes | 7/12 | 10/12 | 346 s |
| splitter-filter | 3/12 | 12/12 | 313 s |
| splitter-split | 2/12 | 12/12 (hosted Qwen4 1/12) | 384 s |
| splitter-merge | 2/12 | 12/12 | 229 s |
| splitter-split-4 | 1/12 | 11/12 | 655 s |
| splitter-merge-4 | 0/12 | 5/12 | 741 s |

- **Splitters are a real weak spot for Qwen4, not the new note.** Hosted Qwen4 already went 1/12 on splitter-split
  before the note. Of the 57 failures, 40 were submitted with ore not arriving and 17 ran out of turns; none
  had a placement error at the end.
- **It submits on the wrong evidence.** In the splitter-merge failures read, a feed belt points away from the
  splitter (the view lists it as a belt end holding ore) and the inserters at the sources show
  `waiting_for_space_in_destination`; it reads that as "items reaching the chest" and submits with none there.
- **The note took:** it reset in 51/72 attempts (Flash-Next 13/72 on the old prompt). Both-lanes, where the note
  came from, is its best task.
- Slow: the four-way tasks run 30 turns at up to 33 min an attempt. No errors.

## The prompt states the splitter's shape (2026-12-25, `flo-qwen4-q8` base, grid, loop, 6 looks, keep, effort low, base/mx/my, x3)

Runs `20261225T053448-*-s1*` (prompt `f18571e3d7cf`, commit `d64ac3d`) against `20261225T092850-*` (prompt
`b00b735d6523`, the same harness at `31b38b9`, run from a checkout of it). The hard seven tasks, 63 attempts each;
`shift` was not run (it stays the test).

| task | old prompt | new prompt |
|---|---|---|
| sideload-lane | 7/7 (2 errors) | 8/9 |
| splitter-both-lanes | 7/8 (1) | 9/9 |
| splitter-filter | 6/8 (1) | 9/9 |
| splitter-merge | 8/9 | 9/9 |
| splitter-merge-4 | 2/9 | 8/9 |
| splitter-split | 7/9 | 9/9 |
| splitter-split-4 | 5/8 (1) | 6/8 (1) |
| **all** | **42/58 (72%), 5 errors** | **58/62 (94%), 1 error** |

- Matching attempts by task, layout and repeat number (57 counted on both sides): 14 pass only on the new prompt,
  2 only on the old (exact sign test p 0.004). By layout: base 15/20 to 19/21, mx 11/19 to 19/20, my 16/19 to 20/21.
- **It also halves the work:** 442 s an attempt against 838, 8.2 turns against 13.3, 2.3 looks against 4.0, 13.7k
  output tokens against 24.5k. Four of the old prompt's five errors are the conversation outgrowing the 131k slot;
  the new prompt had none of those (its one error, and the old's fifth, is the server failing to parse a tool call).
- The gain is largest where the shape matters most (merge-4: three splitters). split-4 is the task left: 6 of 8.
- The old prompt under `keep` (72%) is far better than the 43 of 134 the failure analysis started from; most of
  those attempts were under `notes`. Kept thinking and the stated shape each account for a large part.

**With effort high, a 48k output cap and `min_p` 0 (runs `*-s2*`, same prompt, same 63 attempts): 56 of 63 (89%),
no errors.** Not better than 58 of 62: matched by task, layout and repeat, 3 pass only with these settings and 6
only without. By task: sideload-lane 7/9, both-lanes 8/9, filter 9/9, merge 8/9, merge-4 7/9, split 9/9, split-4 8/9.
568 s an attempt (442), 7.0 turns (8.2), 14.5k output tokens (13.7k). Thinking per turn is about the same length
(mean 5.3k characters against 4.3k, median 287 against 379), so `reasoning_effort` high changes little here on this
server; the cap and `min_p` made no visible difference either. Effort low, 16k cap and the server's sampler stay the
setup. The remaining failures are spread over tasks (no task is below 6 of 8 on either run).

**The other fourteen tasks on the new prompt (runs `*rest-s1*`, base/mx/my, x2): 70 of 77 counted, 7 errors.**
6/6 on belt-straight, drills-both-lanes, inserter-feed, miners-4, pipe-cross, port-underground, power-drills,
red-science and two-items-two-ports; miners-2 5/6; underground-obstacle 5/6; miners-cover 3/3 with 3 errors;
**belt-turn 3/6; green-science 0/2 with 4 errors.** Six of the seven errors are the conversation outgrowing the
131k slot (green-science and miners-cover, at 35 to 45 minutes an attempt).

- belt-turn: all three failures submitted after one or two looks with nothing in the chest, one of them saying the
  plates "reach the inserter's pickup tile". The easy task fails the way the hard ones used to: a claim, not a check.
- green-science: of the two counted attempts one made nothing and one made cable and gears but no circuit or pack
  (credit 2 of 6), in 30 and 19 turns. It is the
  one spatial task the base cannot do at all, and the one nearest the bar.

**The held-out layout, once (runs `*shift-s1*`, hard seven on `shift`, x3): 17 of 21, no errors.** sideload-lane,
both-lanes, filter and split-4 3/3; merge-4 and split 2/3; merge 1/3. The earlier base under `keep` on the old
prompt was 12 of 17 on the same layout. 81% against 71% on about twenty attempts each is inside the noise; the
training layouts (94% against 72%, 60 attempts each) are the evidence for the prompt, and this says only that the
held-out layout does not contradict it.

## Prompt and harness changes after the second failure read (2026-12-27; prompt `82d91cd366d7` for loop/none/keep)

From `tmp/analysis/spatial2/report.md` (223 attempts on prompt `f18571e3d7cf`). Not yet run.

- **A full context or a cut-off tool call ends the attempt and what is placed is graded** (`ended` in the row:
  `context_full`, `cut_tool_call`). They were ERROR rows with no placements, not counted: green-science read 0 of 2
  where 0 of 6 is the honest figure. All 8 errors in those runs were one of the two, and both come from turns cut
  at the 16k output cap (27 of 105 green-science turns ended with no tool call; 0 of 440 in the 48k-cap run). Rows
  also get `cut_turns`, and the log each turn's finish reason.
- **An empty chest prints `contents: empty`.** It printed nothing, and one attempt read that as "not shown but
  presumably receiving".
- **The prompt says how long the grade runs** (the task's ticks; 90 s on the splitter tasks against a 30 s look).
- **One sentence on submitting:** read the last look against the goal; a named chest or lane still empty means not
  yet arrived (look again) or broken (follow the items). 16 of the 22 counted failures were submitted with the last
  look showing the goal unmet, 15 of them with 4 or 5 looks left. A submit warning from the harness is held back
  until this has been measured.
- **An inserter feeding an assembling machine takes only what its recipe needs** (assembling machines only; onto a
  belt or into a chest it moves anything). Every green-science attempt spent its looks separating iron from copper.
- **green-science's goal no longer says the substations power the whole area:** the three rows beyond the plate belt
  and the last column have no power (checked in the game), and four of six attempts lost looks finding that out.
- **"Not allowed here" comes before any other complaint about a placement.** One attempt placed a filter splitter 17
  turns running on a task with no splitters and was told each time that a filter needs a side.

**Run on that prompt (2026-12-28/29; runs `*rest-s3*`, `*rest-s3-48k*`, `*-s3*`; base, keep, effort low).**

| set | prompt `f18571e3d7cf` | prompt `82d91cd366d7` |
|---|---|---|
| twelve ordinary tasks (base/mx/my, x2) | 67/72 | **69/72** |
| belt-turn | 3/6 | 6/6 |
| hard seven (base/mx/my, x3) | 58/62, 1 error | **60/63**, no errors |
| green-science | 0/6 (16k cap; 4 of them errors) | **2/6** (48k cap) |
| miners-cover | 3/6 (16k cap; 3 of them errors) | 4/6 (48k cap) |

- **green-science passed for the first time on the spatial grader: 2 of 6, both on `my`**, in 15 and 16 turns
  (47 and 56 minutes). Two changes went in together (the prompt, and the 48k cap), so this does not say which did it.
- **The 48k cap does not cure the full context, it moves it.** 6 of the 12 green-science and miners-cover attempts
  ended `context_full`, three of them after 3 turns with every turn cut at the cap (about 128k of output in three
  replies). One miners-cover attempt ended that way and still passed on what was placed. The same thing the
  workshop shows after the timeout fix: with kept thinking, a 48k turn is a third of the slot.
- The six failures in the other nineteen tasks: five submitted with the goal unmet (port-underground, miners-2,
  two-items-two-ports, merge-4 twice) and one filter attempt ran out of turns. 3 to 5 failures per 135 attempts is
  not a difference from before that these counts can show; belt-turn 3/6 to 6/6 is the one visible move.

**Thinking kept on the last 3 turns only (2026-12-30/31; `--keep-last 3`, 16k cap; runs `*rest-s4-k3*`, and
`*rest-s4-ctl*` for green-science with all thinking kept at the same cap).**

| task | all thinking, 48k (`rest-s3-48k`) | all thinking, 16k (`rest-s4-ctl`) | last 3 turns, 16k (`rest-s4-k3`) |
|---|---|---|---|
| green-science | 2/6, 3 full contexts | 0/6, 3 full contexts, 1 cut tool call | 0/6, none |
| miners-cover | 4/6, 3 full contexts | not run | 5/6, none |

- The trim ends the full contexts (0 of 12) and miners-cover holds at 5/6.
- green-science is 2 of 18 on this prompt over the three settings. Under the trim the attempts get further (credit
  4, 6, 1, 3, 2, 6 of 6 against 0, 2, 0, 6, 4, 1 untrimmed) and **two built the whole line and delivered 1 and 2
  packs where 3 are needed in the 180 s grade**: a working factory that is too slow, the same shape as the
  workshop's late last machine. Three of the six used all 30 turns without submitting.
- An attempt here takes 75 minutes on average (20 minutes to over 2 hours); six attempts of green-science is most
  of a night.
