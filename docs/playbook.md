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
| The guard | `scripts/template_guard.py` | Inside a built block template only moves toward its plan pass: foreign entities, picking up or turning plan parts, and filters/recipes the template doesn't have are refused, unless a declared rebuild covers the block. `fac_plan_status` lists foreign entities. |
| Steam power | `blueprints/nilaus-steam-power.toml` | 30 boilers, 60 engines; water arrives underground (`fac_place_pipe`). |
| The kit | `scripts/kit.py` → `blueprints/playbook/kit-phase1.json` | Every item Phase 1's templates are built from, the steam block, pipes, poles, drills at 25% of full smelting speed (8,538 items), and the 17 techs Phase 1's machines need. A cheat on purpose: it tests building to plan, not bootstrapping. Everything after Phase 1 is earned. |
| Kit depot | blocks kind `kit` | The kit's chests; no areas or building there, and taking from it isn't counted as hands. |
| Missions | `docs/missions-playbook.toml` | P1a power and plates, P1b Phase 1 science, P1 complete, P2a research gates, P2b oil and red circuits, P2c rocket intermediates, P2 launch. Selected per world in `state/<world>/world-config.json`. |
| Prompts | `agents/shared/FACTORIO.md`, `agents/*/AGENTS.md` | Rewritten for the playbook (the sa-1 versions are at the harness tag). LESSONS.md was reset to 7 lessons that still hold; the rest are in `agents/shared/archive/lessons-sa1-s38.json`. |

## What is the agents' own design

Only what comes from outside the base: ore and coal from the patches to the smelting blocks' input ports,
water to the steam block, pole lines to each block's power point. Those ports are marked "outside the
base" in the brief. Cliffs can't be removed before Vulcanus (cliff explosives need metallurgic science),
so the world is generated with few cliffs and the layout avoids them.
