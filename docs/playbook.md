# The playbook world

From sa-2 on (2026-11-26), the agents build **Nilaus's Nauvis base** from his City Blocks book instead of
designing their own factory. The question the run answers: can agents follow a rigid, proven definition,
block by block, to a rocket? (The user: Nilaus's setup isn't for a beginner, but a rigid definition may be
what agents looking for something to follow need.) sa-1 (sessions 1-38) is kept as baseline
`sa-1-after-s38`, harness tag `harness-sa1-s38`.

## Pieces

| Piece | Where | What |
|---|---|---|
| Block templates | `blueprints/playbook/p1-*.toml`, `p2-*.toml` | The book's "Nauvis Base - Phase 1/2" cut into 50x50 city blocks by `scripts/split_phase.py`: each with its place in the base (`[column from the bus, row]`), neighbours, and edge ports labelled with what they carry (traced from Nilaus's lane combinators through furnaces and assemblers). Neighbouring blocks connect by underground pairs under the street, one end in each template. |
| Build order | `blueprints/playbook/playbook.toml` | Phase 1's 14 steps: the steam block (its block chosen per world, by the lake: `fac_playbook anchor template=nilaus-steam-power`), smelting and the bus, then what eats plates, then what eats those. Phase 2's steps are written when Phase 1 is done. |
| The anchor | `state/<world>/playbook.json` | The block where the bus's row 0 goes (operator: `fac_playbook anchor`). Every step's block follows from it. |
| The brief | `fac_playbook next` / `brief` | Generated per step: block, template, ports in world coordinates, bill of materials, commands in order, done check. Sessions 37-38 showed exact-tile briefs get done in one session; the playbook writes them now, so model comparisons stop measuring the operator's brief. |
| The port check | `scripts/port_check.py`, `fac_check_ports` | Each input port of a placed step against what its template says it carries: fed, unfed (with the tile to end on or the underground entrance to place), wrong_item (where the item joins: a splitter, side-load or drill), wrong_direction, unpowered drills. In `fac_playbook status`, the checkpoint and belt jobs ending at a port. |
| The guard | `scripts/template_guard.py` | Inside a built block template only moves toward its plan pass: foreign entities, picking up or turning plan parts, and filters/recipes the template doesn't have are refused, unless a declared rebuild covers the block. `fac_plan_status` lists foreign entities. |
| Steam power | `blueprints/nilaus-steam-power.toml` | 30 boilers, 60 engines; water arrives underground (`fac_place_pipe`). |
| The kit | `scripts/kit.py` → `blueprints/playbook/kit-phase1.json` | Every item Phase 1's templates are built from, the steam block, pipes, poles, drills at 25% of full smelting speed (8,538 items), plus a feed allowance for the outside feeds (2,000 belts,
100 undergrounds, 40 splitters): 10,678 items, and the 17 techs Phase 1's machines need. A cheat on purpose: it tests building to plan, not bootstrapping. Everything after Phase 1 is earned. |
| Kit depot | blocks kind `kit` | The kit's chests; no areas or building there, and taking from it isn't counted as hands. |
| Missions | `docs/missions-playbook.toml` | P1a power and plates, P1b Phase 1 science, P1 complete, P2a research gates, P2b oil and red circuits, P2c rocket intermediates, P2 launch. Selected per world in `state/<world>/world-config.json`. |
| Prompts | `agents/shared/FACTORIO.md`, `agents/*/AGENTS.md` | Rewritten for the playbook (the sa-1 versions are at the harness tag). LESSONS.md was reset to 7 lessons that still hold; the rest are in `agents/shared/archive/lessons-sa1-s38.json`. |

## What is the agents' own design

Only what comes from outside the base: ore and coal from the patches to the smelting blocks' input ports,
water to the steam block, pole lines to each block's power point. Those ports are marked "outside the
base" in the brief. Cliffs can't be removed before Vulcanus (cliff explosives need metallurgic science),
so the world is generated with few cliffs and the layout avoids them.

## Making a playbook world

1. Pick a seed and look at it: `scripts/scout_world.py` finds an anchor block (room for the base's columns) and
   the patches; the steam block wants a block with a lake to its north and coal near.
2. `scripts/playbook_world.py WORLD --seed N --anchor BLOCK --kit BLOCK --steam BLOCK [--bodies 5 --split
   lead-a:2,lead-b:2] [--replace]`, with the gateway stopped. It runs `new_world.py` (cliffs off, the anchor),
   `stock_kit.py` (non-minable steel chests in the kit block, the kit, the 17 techs) and sets the steam block's
   block. `--replace` first archives the world's save to `data/saves/archive/` and its state to
   `state/archive/`. (sa-2 was made by running the three steps by hand; the script hasn't run end to end yet.)
3. Start the gateway and write the first brief.

## Record so far (sa-2)

| Session | Result |
|---|---|
| 1 | iron-a built 1157/1158; steam block 89/332, no water |
| 2 | steam block finished and running (60 engines); water line rebuilt |
| 3 | boilers fed by belt; copper block built 1129/1132, 21 furnaces, copper 115/min |
| 4 (cut short) | port check: copper ports 0 → 6 of 8 fed; iron 1 of 8; first chains |

What goes wrong is the leads' own design work, the outside feeds: two items joined onto one belt (a splitter
used as a sorter), drills powered by big poles, belts brought to the wrong side of a block. Details per session
in `docs/sessions.toml`.
