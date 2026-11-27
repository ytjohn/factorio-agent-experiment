# Timeline and lessons, 2026-11-21 to 11-27

A week of LLM agents playing Factorio, written up for the blog. Sources: git history, docs/experiments.md (XP),
docs/sessions.toml (ST), docs/model-history.md, docs/spatial-tasks.md. Times are local.
Screenshots with times and notes: [screenshots/](screenshots/README.md). A page version: docs/site/timeline.html.

## The arc in one paragraph

The question was "can a model play Factorio by hand?", aimed at a rocket launch. Saturday rescued an old
embodied-agent mod and established what its actions really do. Sunday put LLM controllers on bodies through a
gateway, in a real play world. From Sunday to Wednesday, about 38 sessions climbed to red science and stalled
around green. The agents handled intent well: goals, coordination, adapting, brute-forcing progress by hand. They
kept failing at physical placement: belt direction, lanes, inserter sides, pole reach. Each fix to the harness let
the next session get a bit further, and each session found new harness bugs. Wednesday and Thursday changed what
success meant, twice: first Nilaus's city-block blueprints, then a playbook that builds the base from templates in a
fixed order. At that point the harness was doing so much that the session measured the harness, not the model.
Thursday night the project split the question in two and started short spatial tasks, graded by the game itself.

## Timeline

### Saturday 11-21: ground truth for one body

- **18:55** The mod (FV Embodied Agent 0.1.3) was imported from its original release archive and ported to
  Factorio 2.1. RCON, a dev server, enemies off.
- **Experiments E1 to E9, about 3 hours:** observe, walk, pathfind, explore, shared world memory, three explorers.
  The rule was one bounded action, then check the world, before any planning.
- **21:43, E10:** the first LLM lead (a Python loop on Claude): 8 turns, $0.09, sensible decisions.
- **22:00 to midnight, E11 to E13:** agent-built drills, then belts, inserters and layout templates, then steam
  power and labs. Automation was researched about 60 s after the labs were fed. Mod versions 0.1.5 to 0.1.9 came
  out of these experiments, each fixing something an experiment exposed.

### Sunday 11-22: the gateway and the first play world

- **Morning:** the mod's API was frozen at 1.0.0 (41 tests). The gateway went in: a websocket server between the
  game and spindle-next controllers, with jobs, leases and game chat.
- **E14:** Sonnet as the controller cost $13.19 in 7 minutes (314 calls, 419k context), and no game event ever
  reached it. GLM Flash on otari did the same for $0.026. GLM became the default.
- **12:29:** the sa-1 play world (Space Age, peaceful, 3 bodies).
- **Sessions 1 to 8:** M0 done in sessions 1 to 2 (steam, labs, automation). Session 4: red science 9.9/min.
  Session 5 was "a step back": iron went to 0/min, and lead context ran to 150 to 270k because sessions carried on
  from the last. Fresh sessions halved the cost. Session 7: templates and a connection check, "best yet". Session
  8: lessons memory, and green science started at 3/min.
- **Evening:** missions switched to science. A production planner came in, built from the game's recipe data, and
  a web viewer with replay.

### Monday 11-23 to Tuesday 11-24: the long middle

- **Sessions 9 to 25.** Session 9 accepted two wrong lessons (more under "the long middle" below). Sessions 10 to
  14 compared Sonnet and GLM as leads. From session 15 both leads ran on GLM, with Sonnet as the reviewer.
- **Session 17:** context went from 275k to 80k and lead cost from about $1.40 to about $0.35 per session, mostly
  by not resending old reasoning (about 68% of the context).
- **Session 20:** M1 done; green about 8.5/min at its best.
- **Session 25:** a single runaway turn of 108,710 tokens led to a response cap (16k, then 48k).
- Green science stalled again and again here. The causes are under "Where green science stalled".

### Wednesday 11-25: what success means, first change

- **Morning:** reasoning effort set to high; 4 to 8 times more lead actions per session (session 27).
- **Afternoon:** city blocks, first 100x100, then 50x50 to match Nilaus. Templates were imported from his
  city-block blueprint book.
- **Session 32:** first brief that put both leads into blocks; a Nilaus science block was built 227/240.
- **Session 34:** M1 done again, on the block: red 21.9/min and green 6/min with no hand jobs.
- **Session 35:** oil processing unlocked.

### Thursday 11-26: the playbook, then the split

- **Session 38:** the first local-model lead (Qwen Flash-Next on m5cave, $0.00); iron went from 2 to 115/min.
- **Morning:** the playbook. Agents build the city-block base in a fixed order from templates; the gateway guards
  the templates and writes each step's brief; Phase 1 materials come as a starter kit (10,678 items). A project
  review ran the same morning.
- **12:44:** the sa-2 world. Session 1: the iron block 1157/1158 built. Session 2: first power (30 boilers, 60
  engines). Session 3: copper 114.6/min.
- **17:49, in the game after session 3 (the user):** mixed ore on the smelter belts, big poles powering the mine,
  the iron feed built to the wrong side of the smelter. All the same free-hand placement mistakes as sa-1.
- **18:52, session 4:** with a port check and pole guidance from those findings; stopped by low memory, then cut
  short.
- **Evening:** stepping back. Steps 2 to 3 of the rethink read like the whole base build could be automated
  mechanically, which raises the question of whether the model is needed. The question split:
  - **Can a model play Factorio?** Short spatial tasks, graded by the game.
  - **Can a Factorio playthrough be scripted?** The harness and the playbook. Useful, but it measures the harness.
- **20:30:** the spatial-tasks design. **21:16:** first GLM results, 5 to 6 of 8 tasks.

### Friday 11-27: spatial results

Harness loop, 6 looks, no rules stated, 3 repeats of 8 tasks (out of 24):

| | GLM, grid | GLM, JSON | Qwen, grid | Qwen, JSON |
|---|---|---|---|---|
| One shot | 17 | 15 | 14 | 13 |
| Loop, 6 looks | 15 | 15 | | |
| Loop + alert summary | 18 | 20 | 21 | 20 |
| Loop + alerts + lanes | 17 | 17 | 22 | 22 |

## Early lessons (Saturday and the first sa-1 sessions)

These are the ones worth a post of their own, because they set up everything after.

1. **Find out what an action really does before planning with it.** The first day ran no planner at all until
   E10. Nearly every experiment found a gap between what the API said and what the game did:
   - A walk arrived 1.1 tiles short.
   - A `stop_walking` in the same tick as `walk_to` was ignored.
   - An unreachable target looked like "still pending", so failure showed only as a timeout.
   - Arrival tolerance (1.1 to 3 tiles) was bigger than mining reach (2.7), so "walk there, then mine" failed at
     random.
2. **Polling can't see failure unless failure is recorded.** Path failures went only to UDP. Mod 0.1.5 added
   `last_results`. Every later layer (jobs, chains, checkpoints) needed the same thing: a reported failure, not
   silence.
3. **Stuck is deterministic.** Bodies snagged at the same shoreline spot every time. A wider path box changed
   nothing. The cause was 8-way steering, and a nudge in the mod (0.1.7) took 3 of 3 snags from stuck to done.
4. **The game has rules the harness has to know:**
   - A burner drill blocks after one item unless something takes its output.
   - An output burner inserter doesn't refuel from the furnace.
   - Agents' hand-crafting didn't count toward trigger research until mod 0.1.9.
   - An inserter's direction is the side it picks up from.
   - Placement uses the tile footprint, not the collision box (a furnace's box missed the drop point by 0.004).
   - The mod moved placements silently.
5. **Fuel dominates the early game.** Coal produced about 0.7/s against 0.6/s burned. "Coal is the bottleneck"
   was the first mission's conclusion, and a fuel keeper became the first standing job.
6. **Cost and context are the first ceiling, not intelligence.** Sonnet: $13.19 in 7 minutes, 419k context. A $5
   daily cap couldn't stop a run already going. Events were lost, so the model ran blind. The fixes came from
   session to session:
   - GLM by default.
   - Fresh sessions instead of continuing.
   - Not resending old reasoning (275k down to 80k).
   - A response cap after a 108k-token turn.
7. **Coordination costs messages.** Two leads took about 8 messages to settle roles in sa-1 session 1, and the
   keeper stood idle next to 60 ore.
8. **Harness bugs look exactly like model mistakes:**
   - An orphaned walk after a gateway restart made the mod refuse walks for 6 minutes, and was read as "wedged".
   - A body twitching defeated the stall check: an approach took 91 s, and 2 s once fixed.
   - A cache bug billed $8.32 for about $1.08 of work.

## The long middle: lessons from sessions 5 to 38

- **Models adapt by brute force.** When a belt didn't work, the leads carried things by hand: 1,079 iron plates in
  session 4, 2,000 ore in session 11, 163 collects in session 19, 836 belts carried into science in session 31.
  Progress went on, but nothing got automated.
- **"Job done" isn't "factory working".** lead-b reported a drill jam fixed because its jobs succeeded. "Placed N"
  said nothing about whether items moved. The answer was checks of the world itself: connection checks, belt
  tracing, port checks, critical checks at checkpoints.
- **Lessons can be wrong and still get accepted.** Session 9 wrote down two lessons about belts (L10, L11) that
  were false. The real cause was the game's fast replace: placing a belt over one keeps the old direction.
  Notes need checking against the game.
- **The same placement mistakes, every week:**
  - **Direction:** reversed lab inserters taking packs out of the labs; an outlet inserter turned 180 degrees
    jamming 1,400 plates.
  - **Lanes:** an unfiltered loader gridlocking the green line; iron on one lane only; a double side-load; coal and
    copper ore mixed on the sa-2 ports.
  - **Power:** a pole gap cutting off the coal drills; big poles where medium ones belong.
- **Fuel and power at every start.** keep_fueled ended with the session, so power was out each time. A one-tile
  coal gap went unfound for a whole session.
- **Templates beat free building, but only if left alone.** A Nilaus block built from its blueprint made green
  6/min unattended (session 34). Leads then filtered and removed parts inside built templates (session 38), so the
  template had to be guarded.

## Where green science stalled

Green needs more connected inputs than red (gears, circuits, inserters, belts). The leads couldn't plumb them, so
they hand-stocked, and harness belt bugs silently broke routes that were built.

| Sessions | What stopped green |
|---|---|
| 5 | 1.4/min while all 12 electric iron drills sat backed up |
| 16 | gears hand-fed, capping green at about 1/min |
| 17 | an unfiltered loader put ore and coal on the green line |
| 18 | the pack maker's input chest ran dry between hand top-ups (1.2/min) |
| 19 | 4.5/min by carrying, then nothing was queued and the labs went idle |
| 22 | an ore line laid over the green belt turned those tiles (about 0.2/min) |
| 24 | a jammed chain: 14 furnaces full, 18 without ore; red and green about 2/min |
| 29 to 31 | a replacement area overlapped the old one; green 0 at the end of 31 |
| 34 | the Nilaus block: 6/min unattended once iron arrived by belt |
| 36 to 38 | one-lane iron, then an empty circuits port; about 40 circuits hand-fed |

## The pivots: what success meant

1. **Rocket launch by free building** (Saturday to Wednesday). Measured: science per minute, missions done.
   Problem: every failure was geometry, buried under walking, inventory, leases and jobs, and mixed up with
   harness bugs.
2. **Don't design, build Nilaus's city blocks** (Wednesday). Templates from a real blueprint book, the leads
   choosing where and when. Science went up at once (green 6/min unattended). The wiring between blocks was still
   free-hand, and that's where the mistakes moved.
3. **The playbook** (Thursday). A fixed build order, starter kits, guarded templates, generated briefs, a port
   check. sa-2 built blocks fast. But the more the harness did, the less a session said about the model. "Can we
   script a Factorio playthrough?" is a fine question, just a different one.
4. **Spatial tasks** (Thursday night). Eight small tasks, each one placement problem from the sessions: belt
   direction, a corner, an underground pair, an inserter, side-loading, two items to two ports, powering drills, a
   template port. Graded by a separate headless Factorio running each attempt on a fresh surface. Two modes kept
   apart: one shot, and a harness loop (place, remove, look, submit). Comparable across models without the harness
   in the way, and a start on a benchmark or an RL environment.

## What the spatial tasks show so far

- **The single placements are solved.** Every model passes an inserter's direction, an underground pair, a port's
  entrance and a pole layout, in one shot.
- **Stating the rules barely helps GLM; it helps Qwen.** With the rules, GLM knew coal had to side-load from the
  south and still built it wrong. Its limit is carrying out a layout, not knowing the mechanic.
- **Looking teaches the mechanic.** With no rules stated, after one look GLM said "a side-load from the north
  lands on the near (left) lane; I need coal to enter from the south". As the user put it: a fresh agent can work
  the mechanics out by looking, but over a long session forgets them, or writes them down and looks them up, which
  is what stating the rules does.
- **More looks alone don't help; better looks do.** 6 looks instead of 3 changed nothing. An alert summary (the
  game's own status icons, items on the ground, unpaired undergrounds) raised GLM from 15 to 18 and 20, and put
  Qwen at 21 and 20. The trigger was GLM seeing two drills with no power and saying "all six powered".
- **Side-loading and crossing two items are still the wall.** Lane contents and a mixed-lane alert came next.
  With them Qwen reached 22 and 22 (side-loading 3 of 6, up from 1 of 6) while GLM fell to 17 and 17. GLM diagnoses the lane correctly, then loses its looks cleaning ore that leaked into its own loop. The
  look world keeps that history; the graded world doesn't.
- **The commonest single error** is a corner belt left facing the old direction.
- **Cost:** a GLM loop run of 24 attempts is about 830k input tokens, about $0.15. Qwen runs locally for nothing.

## Possible posts

1. Rescuing a mod and the first day: ground truth before planning (early lessons 1 to 4).
2. $13 in 7 minutes: cost and context as the first ceiling (lesson 6, session 17).
3. Brute force works: models that carry 2,000 ore instead of building a belt.
4. Green science: where every stall came from.
5. Moving the goalposts on purpose: city blocks, the playbook, and noticing the harness was being measured.
6. Spatial tasks: what a model can't see, and what a look teaches it.
