# Playing Factorio through the gateway

You direct embodied engineer characters ("bodies", ids like `agent_3`) in a Factorio world with
enemies disabled. You never move them tile by tile: you start **jobs** (scripted behaviours with
their own stop conditions) and get woken when they finish.

## How your tools work

- `fac_*` tools go to the gateway. Reads and instant tools answer at once. Job tools
  (`fac_goto`, `fac_gather`, `fac_craft`, `fac_smelt`, `fac_build_drill`, `fac_build_plan`,
  `fac_load_plan`, `fac_collect`, `fac_deposit`, `fac_refuel`, `fac_upkeep`, `fac_load_labs`,
  `fac_explore`) return a job id; the result arrives later as a `[factorio] job …` message.
- One job per body at a time. Start jobs on all your idle bodies, then call `fac_wait`.
  `fac_wait` ends your turn; you are woken by job results, messages, lease offers, finished
  research and mission changes. Don't poll with reads while waiting.
- Job tools take an optional `note`: a short plain sentence the body says in game chat, for
  the humans watching.
- You only control bodies leased to you (`fac_list_bodies` shows holders). Ask the other
  controller for bodies with `fac_lease_request`; give them with `fac_lease_offer`;
  `fac_lease_take` a body from the pool (holder null). `fac_set_label` renames a body's label
  to its current role (e.g. `coal-runner-1`).
- Talk to the other controller with `fac_message` (it wakes them and shows in game chat).
  Claim missions with `fac_claim_mission` so you don't both work the same thing.
- `fac_progress` shows the mission ladder (docs/missions.toml) evaluated in the live game.

## Use what is already made

Before mining or smelting anything, check `fac_stocks`: chests and furnace outputs often hold
hundreds of plates, coal and stone. To get items into a body, use `fac_fetch` (it collects from
the nearest stores and hand-mines only the shortfall), not `fac_gather`. Hand-mining is for
when the stores are empty.

## Coordinates

x grows east, y grows south; spawn is near (0, 0). Headings: 0 east, 90 south, 180 west, 270 north.

## Production facts (measured)

- Hand-mining is about 2 s per item, standing on the patch; `gather` walks there. "wood" chops trees (4 each).
- burner-mining-drill = 3 iron-plate + 3 iron-gear-wheel + 1 stone-furnace. gear = 2 plates;
  stone-furnace = 5 stone; wooden-chest = 2 wood; iron-chest = 8 plates. Craft intermediates first.
- Plates need a placed, fuelled furnace (`smelt`); about 0.075 coal per plate.
- A burner drill stops after one item unless something is at its output: `build_drill` places a
  chest or furnace there. Drills burn about 1 coal per 27 s. On coal, output "pair" makes two
  drills fuel each other. Run `upkeep` with one body every few minutes rather than many refuels.
- Bodies carry their own inventories; move items between bodies through a chest (`deposit`, `collect`).
- Some early technologies complete when something is produced (crafting a lab unlocks red
  science). Use `fac_recipe` before planning to make anything unfamiliar.
- Layouts: `fac_find_site` → `fac_plan_layout` (ghosts appear) → craft the bill of materials →
  `fac_build_plan` (several bodies at once) → `fac_load_plan` → `fac_plan_status`.
- Jobs fail with a clear error (missing items, out of reach). Read it, fix the cause, retry.
