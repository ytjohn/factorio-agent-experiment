# Workshop tasks: can a model run machines with bodies?

Status: design, 2026-11-29, decisions recorded ("Decisions" below). Built (2026-11-29), in `workshop/` (see
workshop/README.md): steps 1 to 4 of "Order of work" and most of step 5: the job runner and both arms, W0 to W6, and
W3-2 with two bodies ("As built" below). Not yet: W5-2, W6-2 and W6-3, the walking-distance variant, the mirrored
variants, workshop replays, and the `handcrafted` check (there is no craft verb to count).

## Why

The spatial tasks ask whether a model can lay out a factory: belt direction, lanes, inserter sides, splitters. A
workshop asks a different question: given machines that are already placed and bodies to carry things, can a model
keep the machines working? Nothing is built and nothing has a direction. The work is planning and coordination:

- **Recipes and amounts.** What each step needs, and how much of it. One green pack is an inserter and a belt,
  which come to 5.5 iron plates and 1.5 copper plates through five other recipes.
- **Order.** Cable before circuits, circuits and gears before inserters, both before the pack.
- **Carrying.** A body holds 80 stacks and reaches about 10 tiles. A furnace across the room means walking;
  machines next to each other can be fed from one spot.
- **Bodies.** With two or three, who does what, and who waits for whom.
- **Routine.** Feeding an assembler by hand twenty times is the same few moves. A model that notices this can write
  the moves down once (see "Jobs" below).

This is how the play sessions actually went. The agents were good at intent and fell back on hand-feeding when
building failed; session 32's lead-a ran a workshop with 20 `fac_workshop_load` jobs and made 30 fast inserters,
120 belts and 105 circuits (docs/sessions.toml). It is also how a gothmud character would naturally work: give a
body a standing job, check on it later. The spatial tasks can't see any of this; the play sessions saw it buried
under everything else.

## No hand-crafting

A body in Factorio crafts gears, cable, circuits, belts and inserters itself at speed 1, faster than an assembler
1 (0.5). Five bodies hand-crafting need no assemblers until a recipe needs a fluid. So in these tasks bodies
cannot craft: the crafting verb is not offered, and a `handcrafted` check (from the mod's crafting accounting,
which already reaches the production statistics) fails any attempt that does. Every intermediate comes out of a
machine.

This is a rule of the tasks, not a judgement on free play. In a free-form workshop playthrough hand-crafting
could be allowed, but agents should be pushed hard to move their crafting into assemblers: it is the habit the
tasks measure.

## What a task is

The same shape as a spatial task (`spatial/tasks/*.toml`) so the loader, the variants, the fixtures and
`check_tasks.py` carry over:

- **Given:** the machines, already placed and powered (an electric energy interface and substations, as in
  green-science). Recipes either preset or left for the model to set. Supply chests (infinity chests, or plain
  chests with a fixed amount when running out is part of the task). Furnaces with their own coal, or with coal in a
  chest when fuel is someone's duty. An output chest.
- **Bodies:** 1 to 3 characters, each with a start position and an empty inventory.
- **Goal:** in words, like the spatial goals ("deliver 20 iron gear wheels to the chest at (14.5,6.5)").
- **Budget:** game time (ticks), plus model turns as in the spatial loop.
- **Checks:** `items_in` for the delivery, `made` with `credit = true` for each intermediate (as green-science
  already does), `handcrafted` at zero.
- **Solutions:** a reference solution, written in the job language below, that must pass; and wrong solutions with
  `fails_on`, as now.

## Verbs

The model talks to bodies through the embodied mod's verbs (docs/mod-api-v1.md), narrowed to what a workshop
needs:

| verb | what it does |
|---|---|
| `look` | The workshop as text: every machine (position, recipe, input and output contents, status such as `item_ingredient_shortage`), every chest, every body (position, inventory, current order or job), game time used and left. Positions matter here (reach, walking), but there's no grid to read. |
| `walk(body, to)` | Walk to a position or a named machine. Takes the game time it takes. |
| `take(body, from, item, count)` | Take from a chest or a machine's output (or input). Must be in reach. `count` may be `all`. |
| `put(body, into, item, count)` | Put into a chest, a machine's input or a furnace. Must be in reach. `count` may be `all`, `half`, `rest`. |
| `set_recipe(body, machine, recipe)` | In reach. Whatever is in the machine comes back to the body, as in the game. |
| `wait(ticks or condition)` | Let game time pass: a number of ticks, or until a machine's output reaches N, or until a body is idle. |
| `submit` | Done; the checks run. |

`craft` is not offered (above). The mod already enforces reach and inventory space, and reports partial puts and
takes ("put 40 of 60: the machine is full"). The play harness's lessons apply: an error says what to do next.

## Time

In the spatial loop time doesn't matter: the model places, then the grader runs the factory. Here it does, so the
game is paused while the model thinks and runs only on orders. Each model turn gives orders to one or more bodies;
the harness then runs the game until something happens: a body finishes its order, a `wait` condition holds, a job
reports, or a tick cap is hit. Then the model gets the next view.

This keeps a slow model or a slow host from losing assembler time to its own thinking, so a 9B model and Opus are
compared on what they decide, not on latency. It's measured on three clocks: game ticks used (how efficient the
plan is), model turns (how much talking it took), and tokens.

## Jobs

The interesting arm. `keep_fueled` in scripts/behaviors.py is already a job: a loop of walk, take, put and wait,
written by us in Python. A job lets the model write its own:

```json
{"body": "agent_2", "name": "copper runner",
 "steps": [
   {"walk": "furnace@5.5,5.5"},
   {"take": {"from": "furnace@5.5,5.5", "item": "copper-plate", "count": "all"}},
   {"walk": "assembler@20.5,20.5"},
   {"put":  {"into": "assembler@20.5,20.5", "item": "copper-plate", "count": "half"}},
   {"put":  {"into": "assembler@20.5,30.5", "item": "copper-plate", "count": "rest"}},
   {"wait_until": {"machine": "assembler@20.5,20.5", "output": "copper-cable", "at_least": 10}},
   {"take": {"from": "assembler@20.5,20.5", "item": "copper-cable", "count": "all"}}],
 "repeat": true,
 "stop_when": {"made": "copper-cable", "at_least": 40}}
```

- The steps are the verbs above, nothing more: walk, take, put, wait_until, set_recipe. No arithmetic, no
  branches beyond `repeat` and `stop_when`. A job is checked when it's given (unknown machines, unknown items, a
  step out of reach of the step before it) and refused with the reason, like a refused placement.
- The harness runs the job and reports to the model only when it ends: finished, stopped, or stuck (a take that
  found nothing three times, a put into a full machine). Each report says which step and why.
- A body runs one job at a time; `cancel(body)` stops it. Plain orders and jobs can be mixed: one body on a job,
  the model steering another by hand.

Every task runs in two arms: **hand** (orders only) and **jobs** (orders and jobs). The difference between them is
the measurement. A model that passes by hand in 60 turns and with jobs in 6 has seen the routine; one that passes
by hand and fails with jobs can play but can't plan a loop. The jobs arm also keeps the context small, which the
24/7 base needs.

## The ladder

Each step adds one thing, so a failure points at one cause. Recipe depth, distance and bodies are separate knobs.

| # | task | bodies | walking | new here |
|---|---|---|---|---|
| W0 | **furnace**: iron ore and coal in a chest, a stone furnace in reach; deliver 20 iron plates | 1 | no | the verbs themselves: take, put, wait, take |
| W1 | **operate an assembler**: iron plates in a chest, an assembler 1 with no recipe; deliver 10 gears | 1 | no | `set_recipe`, a machine's input and output |
| W2 | **fulfill an order**: 20 gears; two assemblers in reach and the time for about 1.5 | 1 | no | using two machines at once to make the time |
| W3 | **smelt and assemble**: copper ore and iron ore in chests, two furnaces 15 tiles from a cable assembler and a gear assembler; deliver 20 cable and 10 gears | 1 | yes | walking; two products at once |
| W4 | **red science**: iron plates, copper plates; a gear assembler and a red science assembler; deliver 5 packs | 1 | no | a chain: one machine's output is another's input |
| W5 | **circuits**: copper plates to two cable assemblers, iron plates from a separate chest, one circuit assembler; deliver 20 circuits | 1 | some | the ratio (3 cable a circuit; two cable machines keep one circuit machine busy) |
| W6 | **green science**: a chest of iron plates and copper plates; assemblers for cable, gears, circuits, belts, inserters and the pack; deliver 5 packs | 1 | some | six recipes, amounts across all of them |
| W3-2, W5-2, W6-2, W6-3 | the same with 2 or 3 bodies and tighter time | 2-3 | yes | splitting the work; one body furnaces, one ferries |

W0 is not in the list we started from. It is there to separate a tool-use failure from a planning failure, which
the small models need (Qwen3.5-9B and Granite failed belt-turn at the tool level, not the layout level).

Coordination needs a task where only coordination works. W6-2 should have one plate chest that both bodies want
and a time budget one body can't meet, so a plan where both queue at the same chest, or one waits while the other
works, runs out of time.

Variants carry over: mirrored and shifted copies (`~mx`, `~my`, `~shift`) change positions and the words in the
goal. A further variant moves the furnaces near or far, to measure walking on its own.

Some reference numbers. Assembler 1 runs at speed 0.5, a stone furnace at 1. Gear: 2 iron plates, 0.5 s. Cable:
1 copper plate gives 2, 0.5 s. Circuit: 1 iron plate and 3 cable, 0.5 s. Inserter: a circuit, a gear and an iron
plate, 0.5 s. Belt: an iron plate and a gear give 2, 0.5 s. Red pack: a copper plate and a gear, 5 s. Green pack:
an inserter and a belt, 6 s, so 12 s each in an assembler 1. A plate takes 3.2 s in a stone furnace. Stacks: 100
for plates, ore and gears, 200 for cable and circuits.

## What's built on, and what's new

Carried over:

- the grader, task files, variants, fixtures with `fails_on`, `check_tasks.py`, and the result rows (spatial/);
- the model clients and the loop (run.py: otari, OpenRouter, the Anthropic SDK), memory arms, notes;
- the `made` check and partial credit (green-science);
- the browser replays (replay.py), with a body layer added;
- the embodied mod's verbs, already tested (32 checks in mod-source/factorio-embodied/tests/), and the play
  harness's jobs as examples (scripts/behaviors.py `keep_fueled`, `collect`, `deposit`; scripts/workshop.py
  `load`, `collect`).

New:

1. **The mod in the grader.** The grader is plain headless Factorio with no mods (spatial/instance.py). It needs the
   embodied mod in the instance's mod list, bodies created per attempt on the attempt's surface, and cleared with
   it. This is the one real piece of plumbing and comes first.
2. **The clock.** Run the game to the next event, as above. Factorio's `game.tick_paused` and `run_ticks`, which the
   spatial grader already uses, are most of it.
3. **The verbs as tools,** with the workshop `look`.
4. **The job runner:** checking a job, running it step by step in game time, and its reports.
5. **The checks** `handcrafted` and, for the summary, machine idle time and walking distance per body.

## Order of work

1. The mod in the grader; one body created and walked on an attempt surface; tests.
2. W0 and W1 with their fixtures, in the hand arm only, run through `check_tasks.py`.
3. A smoke run with one good model (Qwen Flash-Next, cheap and solid) and one small one (Granite), to see that the
   tasks separate them.
4. The job runner and the jobs arm on W0 and W1 (done, with step 5's single-body tasks and W3-2).
5. The rest of the ladder, then the multi-body tasks.

## As built (2026-11-29)

Jobs are as above, with these details settled in the building:

- A job is `{name, steps, repeat, stop_when}`. `repeat` is false (once), true (until `stop_when` or time is up) or a
  number of passes. `stop_when` is `{made, at_least}` (made since the start) or `{in, item, at_least}` (a chest),
  checked after each pass. `wait_until` is accepted as another name for `wait`.
- Checked when given: each step as an order is, and reach: a take, put or set_recipe more than 10 tiles from where
  the walk before it leaves the body (or from where the body is, for the first pass) is refused with "walk to X
  first". A repeating job is checked from its last walk too.
- A failed step doesn't end the job at once: the job waits 5 s and starts its pass again. Three failures in a row
  end it as stuck, and the report names the step and the reason. (Since 2026-12-24 the retry is of the failed step,
  not the pass: "Harness fixes" at the end.)
- Orders given before a job run first; a body on a job takes no orders. `cancel` stops both.
- A wait that would never end fails at once. When every busy body has been waiting at least a second on a machine
  that has stopped for want of something (no ingredients, recipe, fuel or power, or an assembler without enough
  of an ingredient for one more craft), those waits fail with the reason. For example: "circuit-asm has stopped
  (short of copper-cable; input copper-cable 2, iron-plate 14) with 6 of 20 electronic-circuit, and no body is
  bringing it anything: the wait would never end". The rule checks the recipe and not only the machine's status,
  because the game can report `full_output` for an assembler that is in fact out of an ingredient. A wait that
  another body may still feed is left alone.
- The game runs on a turn that queued orders, gave a job, or called `pass_time`. It stops when a body with plain
  orders finishes them, a job ends, `pass_time` runs out, or time is up.
- The jobs arm's prompt is the hand arm's plus a paragraph on jobs and the three tools. The hand arm's prompt was
  unchanged (hash 246d05203973) until 2026-11-30, when `take` and `set_recipe` changed (below); it is now
  1bfbb3d67c49.

The tasks, with the reference's game time and the wrong solutions each must fail on:

| task | budget | reference | wrong solutions |
|---|---|---|---|
| W0 furnace | 120 s | 64.5 s (by job, 67.5 s) | never collects; too little ore; ore into the out chest; a job that gets stuck |
| W1 assembler | 60 s | 10 s (by job, 10 s) | no recipe; collected too soon; the wrong recipe |
| W2 order, 20 gears | 15 s | 10 s | one machine (20 s); uneven, 32 plates and 8 (16 s) |
| W3 smelt and assemble | 100 s | 76.5 s (by job, 82.5 s) | no walk; ore into the assembler |
| W4 red science | 75 s | 55 s | plates into the red assembler; too few gears |
| W5 circuits | 45 s | 35 s | one cable machine; no walk to the iron chest; the cable taken too soon |
| W6 green science | 100 s | 78 s | no belts; cable into the inserter assembler; a wait on circuits with no cable |
| W3-2, two bodies, coal | 80 s | 71.5 s (one body loads and ferries by job, one assembles) | one body alone (time is up); no coal (the furnaces go out at 44 s) |
| W5-2, circuits from ore, two bodies | 60 s | 50 s (one smelts and ferries by job, one makes cable and circuits in three rounds) | one body in order (69.5 s); copper plates into the circuit assembler |
| W6-2, green science, two bodies, one plate chest | 95 s | 83.5 s (west makes gears and circuits in two rounds, east makes belts, inserters and packs in two assemblers) | one body in order (100.5 s); greedy, one body takes all the iron |
| W6-3, green science from ore, three bodies | 100 s | 90 s (smelt and ferry; gears and circuits in two rounds; packs from 30 s) | one body in order (about 108 s); ore into the gear assembler |
| W6-3 x1.25, x1.5, x2 | 100 s | 90 s (the same) | the same; the ore and plates scaled, 2 coal a furnace: a probe of resource accounting |
| W7 keep it fed, 100 gears from 200 ore, 12 turns | 195 s | 183 s (five loads of 40 plates by job; gears delivered by a second job) | two loads (about 214 s); one load (about 264 s) |

The multi-body tasks are built so that one body doing everything in order runs out of time, while a plan that
overlaps the work has room to spare. One body can still pass by overlapping the work itself, ferrying in batches
as the reference's bodies do. W6-2's plate chest holds exactly the plates for 10 packs (55 iron, 15 copper), so a
body that takes more than its share leaves the other short. W6-3 hands parts down a line of three bodies.

W3-2 is the first coordination task: twice W3's order, three furnaces with one coal each, and a budget that one body
doing everything in order can't meet. One body can still pass by ferrying the plates in batches itself; what it
tests is overlapping smelting with assembling, which two bodies make easy.

## Decisions (2026-11-29)

- **Fuel.** Furnaces start topped off with coal, enough for the task. In the multi-body tasks fuel is a duty: the
  furnaces start with a little, coal is in a chest, and one body has to keep them going, like the fuel keeper in
  the play sessions.
- **The view.** Text only, as in the spatial tasks: machines, chests and bodies listed with their positions and
  contents. No map.
- **Bodies.** Named `agent_1`, `agent_2`, `agent_3`, as in play. The model gives out the roles.
- **Turn cap.** Start high for the smoke runs and bring it down from what the attempts actually use, for each arm.

## First smoke run (2026-11-29, hand arm, notes, W0 and W1, x3)

| model | passed | turns | game time | refused / failed steps |
|---|---|---|---|---|
| Qwen Flash-Next | 6/6 | 3–5 | W0 64–66 s (the reference 64.5), W1 10–11 s (10.5) | 0 / 0 |
| Granite 4.2 8B, first run | 4/6 | 4–54 | | 18 / 14 |
| Granite 4.2 8B, after the fixes below | 2/6 | 27–60 | W0 56–84 s, W1 8–24 s | 13 / 4 |

Rows: workshop/results/20261129T204049 (Flash-Next), T204051 and T205007 (Granite).

- Flash-Next plays both as the reference does: take everything, put it in, wait for the whole order, deliver. Its
  game times are within a second of the reference.
- The tasks separate the models, but not as the spatial tasks did: Granite passed belt-turn 0 times in 12 and
  operates a furnace and an assembler most of the time. Tool use is not its problem here; planning is.
- The first Granite run found two harness faults, fixed (commit 73474ad): counts sent as strings (`"2"`) were
  refused, and a wait on an item that doesn't exist (`iron-plates`) waited until time ran out. Unknown item and
  recipe names are now refused when ordered, with the likely name ("did you mean iron-plate?"). Granite also tried
  recipes like `iron-gear-wheel=2,iron-plate`, which now get the same help.
- After the fixes Granite did worse, for a reason of its own: with its counts accepted it moves plates two at a time
  and gears one at a time ("a gear takes 2 iron plates"), one call a turn, and runs out of the 60 turns with game
  time left (W1: 8 of 10 gears in 16 s of 60). Before, the refusals pushed it to `all`. The turn cap is what it
  failed on; the doc's decision (start high, bring it down) holds, but for a model like this the cap is the test.

## Smoke run of the ladder (2026-11-30, both arms, notes, W0–W6 and W3-2)

Flash-Next did three attempts at each task and Granite two, in each arm. The first run (T231202) found the
never-ending wait; the second (T005531) ran on the harness with the fix (commit 9820fcb).

| model | arm | first run | second run | turns | time up | jobs given (stuck) |
|---|---|---|---|---|---|---|
| Qwen Flash-Next | hand | 19/24 | 23/24 | 160 | 1 | |
| Qwen Flash-Next | jobs | 18/24 | 20/24 | 133 | 4 | 45 (9) |
| Granite 4.2 8B | hand | 1/16 | 2/16 | 701 | 0 | |
| Granite 4.2 8B | jobs | 1/16 | 2/16 | 594 | 2 | 22 (1), 19 of them in one W0 attempt |

The turns, time-up, jobs and stuck columns are for the second run.

Flash-Next, second run, per task:

| arm | W0 | W1 | W2 | W3 | W4 | W5 | W6 | W3-2 |
|---|---|---|---|---|---|---|---|---|
| hand | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 2/3 |
| jobs | 3/3 | 3/3 | 3/3 | 3/3 | 3/3 | 1/3 | 2/3 | 2/3 |

- **The ladder is too easy by hand for Flash-Next.** It lost one attempt in 24, on W3-2, where it ran out of ore in
  the furnaces and delivered 34 of 40 gears. It plays every task as the reference does, a few orders a turn.
- **The jobs arm is not better yet, and on W5 it is worse.** Flash-Next writes jobs as long one-pass scripts (a
  "pipeline" of 28 steps, or "make_packs" of 26), not as repeating loops. A script written in advance takes
  `all` the cable before enough is made, and then waits on circuits that can't be made. In the first run the
  harness let that wait run to the end of time. In the second, one W5 attempt still waited to the end because the
  game reported the circuit assembler as `full_output` when it was really out of cable. The rule now checks the
  recipe as well (see "As built"), with a W5 fixture for this case; that came after the second run.
- **A retried pass repeats the steps that worked.** In the other failed W5 attempt, a one-pass "setup" job took 40
  copper plates and then failed on a put (no recipe set yet). The retry began the pass again, found the copper
  chest empty, and the job ended stuck. The same happened on W2 in the first run. The plates were in the body's
  hands, so nothing was lost, but the model had to work that out from the report.
- **Where repeating jobs were used,** on W3-2, they did what they should: one body shuttled plates while the other
  assembled. Two of the three W3-2 attempts passed in each arm. The cheapest passing attempt with jobs took 28k input tokens
  and 24 orders; the cheapest by hand took 33k and 97 orders.
- **Granite fails for the reasons it did on W0 and W1:** small moves, one call a turn, ten attempts at the 60-turn
  cap. It rarely uses jobs. In one W0 attempt it gave 19 one-step jobs, one per move. The ladder doesn't tell us
  more about it.

### Decided: a check-in while only jobs run (2026-11-30)

A job runs until it ends, `pass_time` runs out, or time is up, so a model that gives a long job and no `pass_time`
gets no turn until then. One W5 attempt and one W6 attempt with jobs ended with time up inside a job, with parts
made but not delivered.

For the workshop, the jobs arm now hands the turn back to the model every 15 s of game time while only jobs run
(`--check-in`, in seconds; 0 turns it off). The prompt says so. `pass_time` still sets the model's own wake, and
a turn that changes nothing lets the jobs run on. Each row's `wakes` counts what woke the model: check-in, job
ended, job stuck, wait failed, pass_time, orders done, time up.

This is a crutch for these checks, not the design for long games. There, a fixed wake costs turns once a job is
proven, and the ideal is wake conditions written into the job itself, as gothmud's `mud_wait` lets a model say
which events should wake it. Which Factorio events are worth a wake is not known yet; the `wakes` counts and the
transcripts are where to learn it.

With the check-in, Flash-Next jobs arm x3 (T093912): 20/24 again, but spread differently.

| W0 | W1 | W2 | W3 | W4 | W5 | W6 | W3-2 |
|---|---|---|---|---|---|---|---|
| 3/3 | 3/3 | 2/3 | 3/3 | 3/3 | 3/3 (was 1/3) | 3/3 (was 2/3) | 0/3 (was 2/3) |

- **W5 and W6 were fixed** by the check-in, together with the never-ending-wait rule.
- **W3-2 failed on delivery** in all three attempts. All the plates and parts were made, but 26–36 of the 40
  cable and 14–20 of the 20 gears were in the out chest at the end. The model cancelled and rewrote jobs as often
  as before the check-in (2–6 cancelled per attempt, against 0–7), so the check-in is not clearly the cause. The
  reference leaves 8.5 s to spare, so three attempts can't tell this apart from bad luck.
- **W2's failure** was one job that took longer than the 15 s budget. A 15 s check-in never fires on a 15 s task.
- What woke the model, over all 24 attempts: orders done 55, job ended 29, check-in 25, pass_time 20, step
  failed 7, job stuck 2, time up 2.
- **A harness bug, now fixed:** in one W3-2 attempt a walk failed with the mod's "Agent is already walking",
  after a cancel or a walk that counted as done by distance. In Factorio a stopped walk takes hold only on the
  next tick, so the harness now stops the old walk, runs one tick and starts again (with a test).

Rows: workshop/results/20261129T231202-*, 20261130T005531-* and 20261130T093912-*.

## The multi-body level, first run (2026-11-30, both arms, notes, W5-2, W6-2, W6-3, x3)

Flash-Next by hand passed 3/9 and with jobs 2/9 (T111232). Both arms are far below their 23/24 and 20/24 on the
single-body ladder.

| arm | W5-2 circuits from ore | W6-2 green science, two bodies | W6-3 green science from ore, three bodies |
|---|---|---|---|
| hand | 3/3 | 0/3 (time up, 1, 2 and 4 of 5 parts credited) | 0/3 (4, 0 and 4 of 5 packs) |
| jobs | 1/3 (time up twice, 19 and 20 made) | 1/3 | 0/3 (3, 0 and 3 packs) |

The rows say commit 58158a4, but the three task files were not yet committed then; they are as committed with
this write-up.

What went wrong, by attempt:

- **Exact plates, spent wrong.** W6-2 and W6-3 give exactly the plates the packs need. Most failures overspent
  one part and ran short of another. For example, 10 gears were made where 8 were needed, which left a pack short
  of iron. Several final notes work this out correctly, but only after the plates are gone.
- **Lost items on a recipe change (a harness gap).** One W6-2 jobs attempt changed green-b's recipe to rebalance
  inserters, and its 4 inserters vanished. The game hands a machine's contents back when its recipe changes; the
  mod drops them. Now fixed: `set_recipe` is refused while the machine holds anything ("take them out first").
- **No way to undo a put (a harness gap).** `take` read only a machine's output. A model that loaded the wrong
  machine could not get the plates back ("Confirmed: a machine's input cannot be drained"). Now fixed: `take`
  reads the output and, if the item isn't there, what was put in, as a player can.
- **A starved assembler read as full (a harness gap).** The game says `full_output` for an assembler whose input
  has run out, at least once its output has filled up a little (20 gears did it, 2 did not). One W6-3 attempt took that as an output cap and gave
  up on 4 more gears ("an unsatisfiable wait (gear-asm output ≥3 buffer cap)"). A probe shows gear-asm holds 20
  gears in its output and goes on. Now fixed: the view says `short of iron-plate` when an assembler lacks an
  ingredient, whatever the game's status.
- **Model errors with no harness cause:** the red-pack recipe set in the green-pack assembler (then the model
  concluded green packs take copper and gears); a furnace given `set_recipe`; ore taken back out of a furnace;
  takes from a chest that was out of reach. W5-2 jobs lost two attempts to time: cable couriers that stuck on an
  empty cable machine while the copper was still in the furnaces.
- The wakes over the 9 jobs attempts: job ended 34, pass_time 22, check-in 20, orders done 15, job stuck 13,
  step failed 7, time up 3. Some W6 jobs attempts took long (one 50 min of wall time, 26 turns, 183k tokens out).

The three gaps are fixed, with tests (153 pass), and every fixture still behaves as stated. Rows:
workshop/results/20261130T111232-*.


### Flash-Next again, with the three fixes (2026-11-30, both arms, x3)

| arm | W5-2 | W6-2 | W6-3 | all |
|---|---|---|---|---|
| hand | 2/3 (was 3/3) | 3/3 (was 0/3) | 0/3 | 5/9 (was 3/9) |
| jobs | 1/3 | 0/3 (was 1/3) | 1/3 (was 0/3) | 2/9 |

- **The fixes were used.** `set_recipe` was refused 13 times with "take them out first", each one a loss the
  first run would have taken. The view's "short of X" replaced the game's status throughout.
- **By hand, W6-2 went from 0/3 to 3/3.** One pass came at exactly 95.0 s, the time limit.
- **The jobs arm didn't improve.** Its W6-2 attempts made 4–6 of 10 packs. Jobs stuck on take and wait steps when
  the parts were still upstream, and the model spent the plates on the wrong parts.
- **W6-3 is still the wall.** Failures again ran out of the exact plates (one hand attempt made 11 gears where 8
  were needed). In one hand attempt in each run, it set the red-pack recipe (`automation-science-pack`) in the
  green assembler, though the goal names logistic science packs, and then decided the brief was wrong.
- W5-2 lost attempts to timing: plates left in the furnaces, and a cable courier that waited on an empty cable
  machine.
- Wall time: W6 attempts took 12–61 minutes each and 45–220k tokens out.

Rows: workshop/results/20261130T150302-* and 20261130T150303-* (commit ccd3fa9, hand prompt 1bfbb3d67c49).

### Opus reference on the multi-body level (2026-11-30, both arms, notes, x1)

Opus 5.5 passed all six attempts, each one faster than the reference solution (T174445).

| arm | W5-2 (reference 50 s) | W6-2 (reference 83.5 s) | W6-3 (reference 90 s) |
|---|---|---|---|
| hand | 43 s, 12 turns | 72.5 s, 17 turns | 73.5 s, 20 turns |
| jobs | 42.5 s, 8 turns, 3 jobs | 71.5 s, 18 turns, no jobs | 80 s, 12 turns, 2 jobs |

- No refused calls and no failed steps in any attempt.
- In the jobs arm it mostly gave plain orders. On W6-2 it gave no jobs at all, and all 23 wakes were "orders
  done". Jobs are a tool it reaches for only when a loop repeats (the W5-2 copper ferry).
- Tokens over the six: 1.53M in (most of it cached prefix) and 77k out. Flash-Next's W6 attempts took 80–180k out
  each, and 12–50 minutes of wall time against Opus's 2–3.
- To run it, `spatial/claude_model.py` now translates the tool loop: OpenAI-style tools and messages to Anthropic
  tool_use and tool_result blocks and back, with each assistant turn sent back with its thinking, and a cache
  breakpoint on the last message (tests in tests/test_claude_model.py, no API calls).

The level is solvable well inside its budgets, so Flash-Next's failures there are the model's, apart from the
harness gaps above.

## W7: a task built for jobs (2026-11-30)

Jobs were meant to do two things: let a model think about the work better by writing it down as a script, and let
bodies move materials without the model steering each trip, so the work scales. Neither has shown up so far. The
jobs arm has matched or trailed the hand arm in every run, and Opus passes the multi-body level giving few jobs or
none. The workshop tasks so far don't ask for either: they last about 100 s, need a handful of trips, and fit
well inside 60 turns.

W7 asks for both. 200 ore in four furnaces take 160 s to smelt and the 100 gears take 100 s, and the time is
195 s. So the plates have to go east in four or more loads while the furnaces work: five take 183 s, two take
about 214 s. The task caps the turns at 12 (a task may now set `turns`) and sets the jobs arm's check-in to 60 s
(`check_in`, in seconds) so the check-ins don't use up the turns. Plain orders can still be queued a whole plan
deep, so the hand arm isn't shut out: the question is which arm keeps a long, repeating plan going more reliably.

- If the jobs arm wins here, jobs have a place, and the next step is making them forgiving: a take that finds
  nothing is skipped, and steps can wait on conditions. The wake conditions from the check-in decision belong
  there too.
- If it doesn't, the arm is shelved, and scaling moves into building. That track is the city-block, blueprinted
  style of play, alongside this hand-fed one. Flash-Next managed belts in the earlier harness but struggled with
  splitters, which a city-block build needs.

The W6-3 surplus variants (x1.25, x1.5, x2: the ore and plates scaled, and 2 coal a furnace so fuel is never
short) test the other open question. If Flash-Next starts passing at x1.25, resource accounting is its
bottleneck; if it still fails at x2, the problem is scheduling and dependencies.


### Opus reference on W7 and the surplus variants (2026-11-30, both arms, x1)

Opus 5.5 passed all eight (T215145).

| arm | W7 (reference 183 s) | W6-3 x1.25 | W6-3 x1.5 | W6-3 x2 |
|---|---|---|---|---|
| hand | 172.5 s, 6 turns, 61 orders | 74 s, 23 turns | 75 s, 17 turns | 90 s, 13 turns |
| jobs | 180 s, 6 turns, 3 jobs and 6 orders | 77.5 s, 14 turns | 79 s, 15 turns | 73.5 s, 13 turns |

- **On W7 Opus used jobs when it had them**, and gave no other plain orders beyond the setup. With jobs it wrote
  3.4k tokens, against 8.5k by hand. By hand it queued 61 orders in 6 turns: a long queue of orders is a script
  too, and the turn cap didn't stop it. Both arms finished inside the budget, so W7 separates the arms on cost,
  not on passing, for Opus.
- **Opus doesn't spend the surplus.** It smelted no more iron than it needed (16 of 32 ore at x2 by hand) and made
  15–16 cable each time. All 8 of its W6-3 attempts, exact and surplus, passed with no failed step: the exact plates are no trouble for it.


### Flash-Next on the surplus variants (2026-12-01, both arms, notes, x3)

The rows say commit 8d5e87c: the variant files were in the working tree then and were committed in cdcf9cc,
with no change to the harness code these runs use (T211556).

| arm | W6-3 exact (two runs) | x1.25 | x1.5 | x2 |
|---|---|---|---|---|
| hand | 0/6 | 3/3 | 1/3 | 3/3 |
| jobs | 1/6 | 1/3 | 1/3 | 2/3 |

The question was: if Flash-Next starts passing at x1.25, resource accounting is its bottleneck; if it still
fails at x2, the problem is scheduling and dependencies. The answer differs by arm.

- **By hand, the exact plates were the wall.** Any surplus takes it from 0/6 to 7/9, and x1.25 is 3/3. The passing
  runs didn't play cleaner; the surplus covered their slips. Two of the x1.25 passes and the x1.5 pass put 18
  plates into the gear assembler, where 16 are needed. They also put 10–11 copper plates into the cable assembler,
  where 8 are needed. Looking back at the six exact failures:
  - Three ran short after one slip: a gear stranded with a stuck body, a copper ore pulled back out of the
    furnace, and 22 plates put into gears.
  - Two set the green assembler to automation-science-pack.
  - One ran out of time.

  So it isn't bad arithmetic up front. Flash-Next plans the counts right, then loses a few items along the way,
  and with exact plates there is no slack to absorb that.
- **The two failed hand attempts with surplus have other causes.**
  - x1.5 #0 set the green assembler to automation-science-pack again. It reported "5 automation-science-packs —
    goal met". That's the fourth of 15 hand attempts on W6-3 or its variants to set red science.
  - x1.5 #1 smelted 8 of its 12 copper ore at the start and fetched the last 4 only at 82 s, too late to use. It
    then decided copper had run out ("12 ore → 6 plates"; copper smelts one for one) and submitted 4 packs at
    91 s.

  The dip at x1.5 comes from these two mistakes, not from a trend.
- **With jobs, surplus helps less (1/6 to 4/9), and the failures end with spare material.**
  - At x2, #0 made 27 plates, 28 cable and 6 inserters but delivered only 4 packs before time ran out.
  - The failures are stuck and cancelled jobs: a take out of reach, a take from an empty assembler, a put with
    nothing carried, copper ore put into a furnace already smelting iron. The model then spends turns cancelling
    and reissuing jobs.
  - One attempt also blamed the fuel. It claimed that 2 coal gives "only ~5 plates per furnace", but 2 coal runs
    a stone furnace for about 89 s, about 27 plates.

  For the jobs arm, the problem is scheduling and dependencies.
- **Cost.**
  - Hand passes took 12–26 turns and 164–467k tokens in.
  - Jobs passes took 16–35 turns and 171–626k tokens in.
  - Opus passed all of these in 13–23 turns.

What follows:
- The exact-plates rung measures how well a model tolerates its own slips. Free play is closer to the surplus
  variants, so x1.25 is the fairer gate for Flash-Next's hand play. Exact W6-3 stays as the hard version.
- Setting the wrong science recipe is now Flash-Next's most common single mistake on this level. A view note
  could catch it: a machine set to a recipe that nothing in the goal needs. That would change the prompt, so it
  waits for a decision.


### Flash-Next on W7 (2026-12-01, both arms, notes, x3)

Hand T011400, jobs T014000, commit add39fa.

| arm | passed | game time | turns | orders or jobs | tokens out |
|---|---|---|---|---|---|
| hand | 2/3 | 195 (at the limit), 190; failed at 193.5 with 93 gears | 9, 8, 8 | 129, 141, 78 orders | 43k, 37k, 21k |
| jobs | 3/3 | 186, 172.5, 186 | 9, 12, 12 | 6, 8, 6 jobs (3, 21, 11 orders) | 22k, 54k, 40k |

- **This is the first task where Flash-Next does better with jobs than by hand.** Each jobs run used real repeating
  jobs: haulers ran 9–19 passes, carrying plates east while the furnaces worked. Every run had one or two jobs
  stuck at the end, a take from a furnace that was already empty. That's harmless here because the job was done
  anyway.
- **By hand it was close to the limit.**
  - #0 passed on the last tick, 195 s.
  - #2 ended with 93 gears and 12 plates still in the gear assembler. Its last queue had a take from the gear
    assembler before any gears were there. The take failed, and the steps after it never ran.
  - Long order queues work as a script here too (78–141 orders in 8–9 turns), but one failed step stops the
    whole queue, while a job retries.
- **Tokens are about even.** Unlike Opus, Flash-Next didn't save output tokens with jobs; it spent its savings on
  cancelling and reissuing jobs.
- **So jobs keep a place**, on tasks that are long and repetitive with a turn cap. The next step from the W7 plan
  applies: make jobs forgiving, so that a take finding nothing is skipped or waits instead of counting toward
  stuck. That fits the wake-conditions decision. It waits for a go-ahead.

## Qwen4-35B-A3B on the ladder (2026-12-04, `qwen4-hosted` via otari, both arms, notes, x3)

W0 to W7 without the surplus variants, 3 attempts per task and arm. Rows 20261204T160946 (hand) and T160951 (jobs).
Flash-Next's column adds up all its runs on these tasks, some on earlier harness versions, so read it as a guide.

| task | Qwen4 hand | Flash-Next hand | Qwen4 jobs | Flash-Next jobs |
|---|---|---|---|---|
| W0, W1, W2, W3, W4 | 15/15 | 35/36 | 14/15 | 42/45 |
| W3-2 (two bodies) | 0/3 | 3/6 | 1/3 | 2/9 |
| W5 | 3/3 | 5/6 | 2/3 | 7/9 |
| W5-2 (two bodies) | 1/3 | 5/6 | 0/3 | 2/6 |
| W6 | 3/3 | 5/6 | 0/3 | 7/9 |
| W6-2 (two bodies) | 0/3 | 3/6 | 0/3 | 1/6 |
| W6-3 (exact plates) | 0/3 | 0/6 | 0/3 | 1/6 |
| W7 (12 turns) | 0/3 | 2/3 | 0/3 | 3/3 |
| passed | 22/36 | 58/75 | 17/36 | 65/93 |

Qwen4 used 9.7M tokens in and 1.1M out over 3 hours of attempts, against Flash-Next's 10.4M and 4.7M over 20 hours.

- **The single-body levels are solid: 29/30 across W0 to W4.** Hand play holds up to W6 (3/3).
- **Everything past that fails.** Qwen4 is 2/30 on the multi-body levels, W6-3 and W7, against Flash-Next's 22/57.
  - W6 and W6-2 mostly run out of game time with the chain half built (0 to 7 science packs).
  - W7 with jobs made 74 to 123 gears and delivered 0 to 73.
  - W7 by hand got 97 of 100 into the chest once.
- **Jobs do worse than hand again (17 against 22),** as with Flash-Next.
- **It sends `repeat` as a string.** 22 job calls gave "True", "4" and the like. The harness refuses those as
  malformed; the model often sent them again, and in W7 they were most of the refusals (21). Accepting
  "true"/"false" and numeric strings would be a small change, but it isn't what sank W7.
- **It's fast and spends few output tokens.** It stops early rather than checking its work: 13 failures
  were submitted, and 14 ran out of game time.

For gothmud, Qwen4 handles single-body sequences well and long multi-body planning poorly. Flash-Next is
better here, as it was on the spatial tasks.

## Qwen4-35B-A3B local on fran (2026-12-05, llama.cpp Q8_0, both arms, notes, x3)

The same 12 tasks as the hosted run, served by llama.cpp v1.1.1 (HIP, gfx1151) on fran: ggml-org Q8_0 with its
MTP draft head, 2 slots, `OTARI_BASE_URL=http://localhost:8090/v1`, model `qwen4-q8`. Effort `low`: the Qwen4
template knows only low/high/xhigh/off and llama-server refuses `medium` (400); hosted `medium` reasons about as
long as `low`. Rows 20261205T180732, T214057 and T222351 (hand and jobs); T180732 also holds W6-3 x1.25 rows
from a launch without `--tasks`, which are left out below.

| task | local hand | hosted hand | local jobs | hosted jobs |
|---|---|---|---|---|
| W0, W1, W2, W3, W4 | 14/15 | 15/15 | 12/15 | 14/15 |
| W3-2 (two bodies) | 0/3 | 0/3 | 0/3 | 1/3 |
| W5 | 3/3 | 3/3 | 1/3 | 2/3 |
| W5-2 (two bodies) | 0/3 | 1/3 | 0/3 | 0/3 |
| W6 | 3/3 | 3/3 | **1/3** | 0/3 |
| W6-2 (two bodies) | 0/3 | 0/3 | 0/3 | 0/3 |
| W6-3 (exact plates) | 0/3 (1 error) | 0/3 | 0/3 | 0/3 |
| W7 (12 turns) | 0/3 | 0/3 | **1/3** | 0/3 |
| passed | 20/36 | 22/36 | 15/36 | 17/36 |

- **The quant plays like the hosted model,** two attempts behind in each arm, within the noise of three repeats.
  Same shape: single-body levels pass, multi-body levels fail. It took one W6 and one W7 with jobs where hosted
  took none.
- **It is slower:** median attempt 211 s by hand and 215 s with jobs, against 122 s and 85 s hosted. Decode is
  ~30-40 tok/s with both slots busy, and W6-3 attempts generate 25k-95k tokens, so one attempt can take an hour.
- **llama-server refuses a history holding a tool call with truncated JSON arguments** (HTTP 500, "Failed to
  parse tool call arguments as JSON"), on every retry, so the attempt dies (W6-3 hand #0). Hosted endpoints pass
  the string through. Before fran serves real sessions, the harness should repair or drop such arguments.

## Qwen4 on axel, W7 after the repeat fix (2026-12-10, vLLM FP8, both arms, notes, x3)

Two harness changes before this run:
- **A job's `repeat` given as text is read as its value** (`"true"`, `"false"`, `"4"`; shop._repeat). Qwen4 sent it
  as a string in every jobs run so far, and those jobs were refused (22 calls in the hosted run).
- **`--model axel-qwen4`** calls the provider pi's ~/.pi/agent/models.json names, at its own endpoint, key and
  `thinkingLevelMap` (the server refuses `medium`; the map sends it as `low`), with no doppler. Served by vLLM from
  the Qwen4-35B-A3B FP8 checkpoint. Rows now record the effort actually sent.

Rows 20261210T221716 (hand and jobs).

| W7 (12 turns) | axel | hosted | fran Q8 |
|---|---|---|---|
| hand | 0/3 (26, 26, 80 gears) | 0/3 | 0/3 |
| jobs | **2/3** (100, 60, 100 gears) | 0/3 | 1/3 |

- **Every jobs attempt sent `repeat: "true"`, 9 jobs in all**, now accepted. The two passes are each three or four
  repeating jobs (plates to the gear assembler, gears to the out-chest) set up in six turns and left running.
- By hand it can't keep pace: each turn moves one load, and 12 turns aren't enough for 100 gears.
- Attempts take 2-12 min (137-727 s), between hosted and fran.

## Qwen4 on axel, the whole ladder (2026-12-10, vLLM FP8, both arms, notes, x3)

With the repeat fix, the same 12 tasks as the hosted run. Rows 20261210T225143 (hand and jobs). Effort sent: low.

| task | axel hand | hosted hand | axel jobs | hosted jobs |
|---|---|---|---|---|
| W0, W1, W2, W3, W4 | 15/15 | 15/15 | 13/15 | 14/15 |
| W3-2 (two bodies) | 0/3 | 0/3 | 0/3 | 1/3 |
| W5 | 3/3 | 3/3 | 3/3 | 2/3 |
| W5-2 (two bodies) | 0/3 | 1/3 | 0/3 | 0/3 |
| W6 | 3/3 | 3/3 | 0/3 | 0/3 |
| W6-2 (two bodies) | 0/3 | 0/3 | 0/3 | 0/3 |
| W6-3 (exact plates) | 0/3 | 0/3 | 0/3 | 0/3 |
| W7 (12 turns) | 1/3 | 0/3 | **3/3** | 0/3 |
| passed | 22/36 | 22/36 | **19/36** | 17/36 |

- **W7 with jobs went 3/3**, from 0/3 hosted: the repeat fix. With the W7-only run above, 5/6 on axel.
- **Otherwise the same model:** the single-body levels pass and the multi-body levels fail, in both arms.
- **Refused calls with jobs fell from 58 to 48**, and none are about the form of a job any more: 16 are a new job
  for a body already on one (cancel it first), 6 a walk to a name that isn't given, 3 a step out of reach.
- Median attempt 197 s by hand and 155 s with jobs, against 99 s and 84 s hosted (three runs shared the server).
  No errors.

## Replays (2026-12-04)

`workshop/replay.py` writes a page that steps through a recorded attempt, like the spatial replays:

    .venv/bin/python workshop/replay.py workshop/results/<run>/<task>-<repeat>.json

**How it works.** It doesn't redraw the record. It re-runs run.py's own loop on a fresh grader, with a stand-in
model that gives back the recorded replies in order. While the game runs between turns, it keeps a frame every
game second. The page shows:
- the workshop with the bodies and their trails, and what each machine and chest holds;
- the model's words, its thinking, each call and what came back (refused calls in red);
- the view it was shown, and the final checks.

**Checking against the record.** Each tool result and view is compared with the record. An attempt is built
where the original was (its origin moves along the map with each attempt the grader ran before it), otherwise
walking paths round differently.

**When replays drift.** Five of the six replays below are exact. The W6 jobs one drifts by 3 results: a body
ends up at a different point in its job, and then a machine's contents differ. A likely cause is pathfinder
state the original grader carried over from earlier attempts; this isn't proven. The page says when a replay
differs from the record.

| replay | what it shows |
|---|---|
| Flash-Next W7 jobs #0, pass | agent_1 on repeating plates-east jobs (9, then 7, then 4 passes) while agent_2 runs gears to out-chest: the pattern W7 asks for |
| Qwen4 W7 jobs #2, fail | at 90 s agent_1 stands idle with 10 plates while gear-asm is short of plates; 6 of its 10 refused calls are jobs with `repeat` sent as a string |
| Qwen4 W7 hand #1, fail | 97 of 100 gears delivered by hand in 11 turns |
| Qwen4 W3-2 hand #1, fail | two bodies, smelting and assembling: the cable and gears come up short |
| Qwen4 W6 hand #0, pass | green science by hand |
| Qwen4 W6 jobs #2, fail | one green science pack in the chest (drifts 3 results from the record) |

## Harness fixes from the Qwen4 failure analysis (2026-12-24)

Three faults in what the harness told the model, found in the 106 failed Qwen4 attempts
(`tmp/analysis/workshop/report.md`). Rows from before and after are not like for like on the tasks and arm each one
touches.

- **Out of reach was reported as something else.** `shop.py` `_why` explained every refused put into an assembler
  as "`<machine> has no room for more <item>`" and every refused put into a furnace as "a furnace takes ore", without
  looking at the mod's error, which was "Entity is out of reach". The model went looking for input caps that don't
  exist. Now any put or take out of reach says "`belt-asm is out of reach: agent_2 is 14.2 tiles from it and a body
  reaches about 10; walk to belt-asm first`" (a take used to say "Entity is out of reach"), and "no room" is kept for
  the mod's "insufficient space". Both arms; a tool result, so no prompt hash changes.
- **A failed job step restarted the pass.** The retry after 5 s began at step 1, so a one-shot job that opened with
  fixed takes took and fed again (W6 jobs: 22 to 40 gears made where 8 were needed; first seen on W5 and W2 on
  2026-11-30, above). Nothing in the design asked for the restart. The job now retries the step that failed, with
  the steps after it still queued, and "3 times in a row" counts that step only. The jobs paragraph of the prompt
  says so ("tries that step again, without redoing the steps before it"): the jobs arm's hash goes from
  e64410ebca63 to 707eceaf6576. The hand arm's is unchanged (1bfbb3d67c49). Replays of earlier jobs attempts in which
  a step failed will drift from their records.
- **W6-3's furnaces were "fuelled for the job".** True only if the ore is split: each furnace holds 1 coal, 4 MJ,
  and a stone furnace burns 90 kW for 3.2 s a plate, so 13 plates a furnace (39 in all for 24 ore), and all 16 iron
  ore in fe-a stops at 13 with no coal to add. The goal now says "(1 coal each, enough for 13 plates a furnace;
  there is no more coal)". The x2 variant had the same gap (2 coal, 27 plates, 32 iron ore) and says so too; x1.25
  and x1.5 (20 and 24 iron ore against 27) are left as they were. Fixtures and checks are unchanged. The goal is not
  part of the prompt hash, so rows on these two tasks carry the same hash before and after.

### After the fixes: base Qwen4, x3 a task and arm (2026-12-26, runs `20261226T0102*flo-qwen4-q8-{hand,jobs}-mem-notes`, commit `d680519`)

| task | hand | jobs | before (same model, earlier runs) |
|---|---|---|---|
| W3-2 | 0/3 | 0/3 | 0/3, 0/3 |
| W5-2 | 0/3 | 1/3 | 0/3, 0/3 |
| W6 | 3/3 | 1/3 | 3/3, 0/3 |
| W6-2 | 0/3 | 0/3 | 0/3, 0/3 |
| W6-3 | 0/3 | 0/3 | 0/3, 0/3 |
| W7 | 1/3 | 0/3 | 1/6, 6/7 |

The fixes are in what the model sees (77 "is out of reach" messages across the 36 transcripts, no "has no room")
and they change nothing that counts: the multi-body levels are 1 of 24 against 0 of 24. No errors. (Corrected 2026-12-27: 34 of the 545 turns, in 13 attempts,
are 30k+ characters of thinking with no reply and no call, cut at the 16k output cap; the workshop log records no
finish reason, which is why a first count found none.) The failures are short deliveries with the intermediate items made (W6-2 and W6-3: circuits, gears,
often the inserters and belts are all made, and 0 to 7 packs reach the chest of the 5 or more asked) and most of
them end on the clock, not on a wrong submit. So the harness faults were real but were not what fails these levels;
what fails them is getting two or three bodies through the work in the time, as the analysis said. W7 jobs fell from
6/7 to 0/3, all near misses (84, 85 and 99 packs of 100) with no failed step in any of them, so the retry change
did not run there. Four of the five W7 failures used all 12 turns with game time left (the task caps the turns);
the view shows no turn count (tmp/analysis/workshop2/report.md).

## Harness changes after the second failure read (2026-12-27)

Five changes to what the harness does and shows, from the read of the 36 base-Qwen4 attempts of 2026-12-26
(`tmp/analysis/workshop2/report.md`; 23 of them failed multi-body attempts). Each fault was confirmed in the code
before it was changed. Rows from before and after are not like for like in either arm: the hand arm's prompt hash
goes from 1bfbb3d67c49 to 57c9d5f3b05c and the jobs arm's from 707eceaf6576 to 4187650cf3cd. The hash now covers
all the fixed text the model is given (the system prompt and tools, the messages between turns, and a version
string for the view, `shop.VIEW`); the hand arm's used to cover `SYSTEM`, `TOOLS` and `NOTES` only. Replays of
earlier attempts will drift from their records wherever a turn had a refused call.

- **By hand, a wait could not be stopped.** A body on a wait that could not end stayed on it and new orders queued
  behind it: in 5 of the 12 hand failures one body lost 44 to 90% of the game this way, and it is the main cause of
  3 ("Agent_2 stays stuck; ignore it."). `cancel` was a jobs-arm tool only (`run.py` took it only when
  `arm == "jobs"`); `shop.cancel` already dropped a body's queue with a wait in progress. Both arms have it now:
  "Stop a body now: the order it is on (a wait or a walk included) and every order queued behind it are dropped."
  The system prompt says that an order for a busy body queues behind what it is doing and that cancel empties the
  queue.
- **Waits that cannot end are refused when ordered**, in orders and in job steps (`shop._wait_can_end`), with the
  reason. 17 of the 23 had a wait of 10 s or more that never ended. Refused: a wait on a chest (the wait reads a
  machine's output, which a chest does not have; W5-2 hand #1 lost a body for 47.5 s to one); a wait on a furnace
  for something no furnace makes; a wait on an assembler for an item its recipe does not make (a wait for belts in
  green-a's output, where belts are an input, ran out W6-2 hand #0's last 34 s). A set_recipe that is queued for any body, in a running job, or earlier in the same job counts as
  the machine's recipe. Left alone, because another body may yet make them possible: a wait for more than the
  machine can make from what it holds, a wait on a machine nobody is feeding (the run-time check, `_deadlocked`,
  still fails those when every busy body is stalled), a wait another body's takes keep from being met, and a wait
  on an assembler with no recipe yet (another body may set it, later in the same turn; a refusal there would also
  hold the game for the turn).
- **The view says what a body waits for and for how long**: "waiting for 3 iron-plate in iron-a's output (it has
  0), 12.5 s so far", "waiting 3000 ticks (50 s), 1.0 s so far", where it said `doing wait {...}`.
- **A refused call holds the turn.** With jobs, 20 turns in 12 of the 18 attempts gave one body a job that was
  refused while another's was accepted, and the game ran 5 to 15 s with the first body idle; every one of the 11
  jobs-arm multi-body failures has such a turn. The hand arm did the same with a refused order. Now, in both arms,
  a turn with any refused call runs no game time: the accepted orders and jobs stay queued (a pass_time in it is
  dropped), the model is told so with a view, and they run after its next turn if nothing in that is refused; what
  became of orders held this way is listed with that turn's events. The system prompt says it.
- **A job's wait steps are no longer reach-checked.** Half of those refusals were for a `wait` step on a machine
  out of reach, which an order by hand never checked (a wait only watches the machine). `_check_reach` skips waits.
- **Every view says which turn is next** ("Your next reply is turn 7 of 12.", above "Game time"), and the prompt
  says every reply uses a turn, a pass_time call included. 4 of the 5 W7 failures used their 12 turns with 40 to
  119 s of game time left; the two with jobs had repeating jobs on pace and spent the turns on pass_time calls of
  1 s and 10 s.
- **A turn cut at the output cap is told so and counted.** 35 turns in 14 of the 36 attempts were 40 to 57
  thousand characters of thinking with no reply and no call, answered with "Use the tools: give orders, look, or
  submit when done." A turn with neither now gets "Your last turn ended with no reply and no order: your thinking
  ran to the output limit. Decide with less deliberation and give orders now." (if the server says the turn ended
  for another reason, it gets "Your last turn ended with no reply and no order." and the old text); a reply with
  text and no call gets the old text. Each assistant entry in the log carries the server's `finish_reason`, and the
  row has `cut_turns` (turns that ended on `length`, or with neither text nor call where no reason was given) and
  `held_turns`.

Not changed: no submit check (it would have touched 1 of the 23), the tasks' time limits (W3-2 stays at 80 s), and
walking speed and carrying capacity are still not stated. `training/recovery.py` recognises a nudge by "Use the
tools" and does not know the new cut message or the held-turn message.

### The ladder on the new harness: base Qwen4, hand arm, W5-2 / W6-2 / W6-3, 6 attempts a level (2026-12-27/28)

**Step wa, notes memory, 16k cap** (runs `20261227T1934*-wa*`, prompt `57c9d5f3b05c`, commit `9f01df2`+):

| level | passed | delivered | Dec 26 (old harness) |
|---|---|---|---|
| W5-2 | 5/6 | 20, 20, 19, 20, 20, 20 of 20 | 0/3 |
| W6-2 | 0/6 | 8, 7, 0, 0, 0, 1 of 10 | 0/3 |
| W6-3 | 0/6 | 1, 3, 0, 0, 0, 0 of 5 | 0/3 |

No errors. The harness changes alone carry W5-2 (cancel was called 38 times and 26 impossible waits were refused in
the first 11 attempts; no attempt had more than one held turn). They do not carry green science. 9 turns were cut
at the output cap, all on W6-2 and W6-3.

**Step wb, kept thinking, 48k cap** (runs `20261227T2154*-wb*`, prompt `af82bfbf9e32`; stopped on 2026-12-28 with
W6-3 unfinished, see below):

| level | passed | delivered | step wa |
|---|---|---|---|
| W5-2 | 3/4, 2 not counted | 20, 20, 11, 20 of 20 | 5/6 |
| W6-2 | **4/6** | 10, 0, 10, 10, 10, 0 of 10 | 0/6 |
| W6-3 | 0/0, 2 not counted | | 0/6 |

W6-2 by hand is the first multi-body green science a local model has passed here: four of six, from none on
any earlier setup. Passing attempts take 7 to 9 turns and 39 to 110 minutes; the two failures
delivered nothing. The four attempts not counted are the conversation outgrowing the 131k slot (W6-3 used 900k
input tokens over 13 to 15 turns before it did).

Two harness faults found in this step, fixed before the rest was run (`run: the request timeout grows with the
output cap`):
- The model client gave up on a request after 900 s and asked again. At a 48k cap a long turn cannot finish in that
  time on flo (about 18 tokens a second), so it was regenerated from scratch, up to 20 times: 31 such retries in
  this step, about 7.5 hours of generation thrown away. The timeout is now the larger of 900 s and the cap / 8.
  (The 16k runs had none; the spatial 48k run of 2026-12-25 had 7.)
- A full context was an ERROR row in the workshop too. It now ends the attempt, which is graded as it stands
  (`ended: context_full`), as in the spatial harness.

W6-3 under wb is rerun as `wb2`, and step wc (`--hint pace`) runs on W6-2 and W6-3 only.

**After the timeout fix (2026-12-28): `wb2` (keep, 48k, W6-3) and `wc` (the same with `--hint pace`, W6-2 and W6-3).**
Runs `20261228T0801*-wb2*` and `20261228T1210*-wc*`; no client retries in either.

| step | level | passed | delivered | ended on a full context |
|---|---|---|---|---|
| wb2 | W6-3 | 1/6 | 0, 0, 5, 1, 0, 1 of 5 | 5 of 6, after 5 to 8 turns |
| wc | W6-2 | 0/6 | 0, 0, 0, 9, 0, 0 of 10 | 3 of 6 |
| wc | W6-3 | 0/6 | none | 4 of 6 |

- The one W6-3 pass (wb2) is the first on three bodies.
- **wc cannot be read as "the pacing paragraph hurts".** It differs from wb in two things: the paragraph, and the
  timeout fix. Under the old 900 s timeout a turn that thought past about 18k tokens was thrown away and drawn again,
  so wb's turns were in effect capped near 18k by resampling. With the fix a turn runs to the full 48k (14 turns
  cut at the cap across these 18 attempts) and is kept, and the 131k context is full in 5 to 9 turns: 12 of 18
  attempts ended that way, most with nothing delivered. wb's 4 of 6 on W6-2 was measured under the accidental cap.
- So the 48k cap with kept thinking is the problem here, as it was for spatial green-science: the model does not
  stop thinking, and the thinking is what fills the context. Untested and needed to untangle this: W6-2 with kept
  thinking at a 16k cap (cut turns are now told so), with and without the paragraph.

**Kept thinking at the 16k cap (2026-12-29): `wd`, and `we` with `--hint pace`.** Runs `20261229T1108*-wd*` and
`20261229T1553*-we*`, 6 attempts a level.

| step | W6-2 | W6-3 | ended on a full context | ended on a cut tool call |
|---|---|---|---|---|
| wd (keep, 16k) | 2/6 | 0/6 | 2 of 12 | 1 |
| we (keep, 16k, pace) | 2/6 | 0/6 | 6 of 12 (5 of them W6-3) | 1 |

- **W6-2 with kept thinking passes about a third to two thirds of the time, whatever the cap:** 4/6 (wb, accidental
  18k), 2/6 (wd), 2/6 (we), against 0/6 with notes (wa). 8 of 18 with kept thinking against 0 of 6 with notes is the
  finding; the differences between wb, wd and we are inside what six attempts can show.
- **The pacing paragraph does nothing measurable** (2/6 with and without), and it is dropped.
- **W6-3 is 1 of 24 across wb2, wc, wd and we.** Three bodies is beyond the base on this harness.
- The 16k cap does not keep the context from filling either: attempts run 13 to 28 turns at 0.5 to 1.7 million
  input tokens, and 8 of 24 here still ended full. The context is filled by kept thinking over many turns, not by
  one long turn.

**Thinking kept on the last 3 turns only (2026-12-30): `wf`** (`--keep-last 3`, keep, 16k; runs `20261230T1725*-wf*`).

| step | W6-2 | W6-3 | ended on a full context | mean input tokens per attempt |
|---|---|---|---|---|
| wd (all thinking kept) | 2/6 | 0/6 | 2 of 12 | about 830k |
| wf (last 3 turns) | 0/6 | 1/6 | 0 of 12 | 331k |

- The trim does what it was built for: no attempt filled the context, and attempts cost under half the input.
- It does not raise the pass rate. 1 of 12 against 2 of 12 is no difference at these counts, but with the earlier
  runs W6-2 stands at 8 of 18 with all thinking kept and 0 of 6 with three turns of it, the same 0 of 6 as notes.
  That leans towards the old thinking being used, not just carried; six attempts cannot settle it.
- A full context was therefore not what stood between the base and these levels: take it away and the attempts
  fail on the build instead.
