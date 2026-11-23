# Mod API v1: what "done" means for fv_embodied_agent

Status: 2026-11-22. Mod is at **0.2.0**: fleet verbs and the first building verbs are in (see
"Progress" below). v1.0 is the first release the long-running
play world takes; after that the mod changes only for parity bugs.

## The boundary

| Layer | Owns | Changes need |
|---|---|---|
| **Mod** (Lua, in the save and on every client) | Being a body: anything that takes game ticks (walking, mining, crafting time) or costs something physical (reach, inventory, materials). No strategy. | Server restart + client sync |
| **Gateway** (Python, holds the one RCON connection) | Composition: behaviours with stop conditions, layouts, plans/ghosts, world memory, upkeep, leases between controllers | Process restart only |
| **Controller** (spindle-agent, or `lead.py` today) | Strategy, missions, cooperation | Nothing in the game |

**Rule for spotting a gap:** if Python has to run raw `/sc` Lua that *changes the world on an
agent's behalf* (moves an item, builds, configures a machine), that is a missing mod verb.
Raw `/sc` *reads* (statistics, entity scans, prototypes) are fine and stay in Python.
Admin calls (`admin.add_items`, `teleport`) are for labelled tests only, never missions.

Every mod change so far (0.1.5 – 0.1.9) was a parity bug, a place where an agent body behaved
differently from a player. v1 is therefore defined as **parity with a player for every action
a player needs to launch a rocket** (enemies off, so no combat).

## Verbs that exist (per-agent interface `agent_N`)

| Area | Verbs | Notes |
|---|---|---|
| Movement | `walk_to`, `stop_walking`, `teleport` | Async; stall nudging (0.1.7), unwedge (0.1.8) |
| Mining | `mine_resource`, `stop_mining` | Ore, stone, trees, rocks, wreckage |
| Crafting | `craft_enqueue`, `craft_dequeue` | Counts in production stats (0.1.9) |
| Building | `place_entity` (incl. `ghost=true`; revives matching ghosts), `pickup_entity`, `remove_ghost` | |
| Inventories | `put_inventory_item`, `take_inventory_item`, `get_inventory_items` | fuel, chest, furnace in/out, lab, … |
| Machine config | `set_entity_recipe`, `set_entity_filter`, `set_inventory_limit` | Assemblers, filter inserters, chest bars. Not exercised yet |
| Research | `enqueue_research`, `cancel_current_research`, `get_research_queue`, `get_technologies` | Trigger techs work for agent crafting |
| Observation | `inspect` (with `last_results`), `inspect_entity`, `get_reachable`, `get_placement_cues`, `get_recipes`, `get_chunks_in_view` | |
| Admin | `create_agent(s)`, `destroy_agent(s)`, `list_agents`, `add_items`, `clear_inventory`, `unlock_technology`, spectator | Admin setting must be on |

## Verbs v1 needs

Each verb gets an acceptance test in `mod-source/factorio-embodied/tests/` (the suite that has
32 checks today). "Mission" means the gateway will rely on it in normal play.

### Building and configuring

| Verb | Spec | Acceptance test |
|---|---|---|
| `rotate_entity(name, pos, reverse?)` | Rotate a placed entity in reach, like the R key | Rotate an inserter; its drop target changes |
| `build_blueprint(bp_string, pos, direction?)` | Import a blueprint string into a temporary stack and place it as ghosts for the agent's force (`build_blueprint`, `build_mode=forced` off). Returns ghost count and blocked count | A 2-furnace blueprint makes ghosts that `place_entity` then revives |
| `create_blueprint(area) -> bp_string` | Read-only capture of an area | Round trip with `build_blueprint` matches entity set |
| `mark_deconstruct(area, filter?)` / `cancel_deconstruct` | Order bots to remove; also lets an agent queue its own pickups | Marked entity shows `to_be_deconstructed` |
| `copy_settings(from_pos, to_pos)` | Recipe/filter copy, like shift-click paste | Assembler B gets A's recipe |
| `set_request(entity_pos, slot, item, count)` | Requester/buffer chest requests | Request reads back |
| `set_inserter_filter(pos, items[], mode?)` | **Next release (1.1.0).** Set or clear an inserter's item filters (whitelist/blacklist), in reach. Session 7: a lead removed a lab feed's filters (by re-placing) and had no way to put them back | Filtered inserter moves only the named item; clearing restores all |
| `connect_wire(a, b, color)` / `set_circuit_condition` | **Optional.** Only if a mission needs it (train stops, oil cracking balance) | — |

### Vehicles and trains (M5)

| Verb | Spec | Acceptance test |
|---|---|---|
| `enter_vehicle(pos)` / `exit_vehicle` | Car or locomotive in reach | Agent's `vehicle` is set / cleared |
| `drive(direction, accelerate, ticks)` | Car only; trains drive themselves | Car moves > 10 tiles |
| `place_rail(path)` | Lay straight and curved rail along waypoints with the 2.x rail planner semantics; consumes rail items | 30-tile loop with one curve is connected |
| `set_train_schedule(train_pos, stops)` / `set_stop_name(pos, name)` | Schedule with simple wait conditions (full/empty/time) | Train goes A→B→A |

### Equipment and robots (M4)

| Verb | Spec | Acceptance test |
|---|---|---|
| `equip_armor(item)` | Put armour on the character | `get_inventory(character_armor)` holds it |
| `insert_equipment(item, grid_pos?)` / `remove_equipment` | Personal roboport, solar, batteries | Grid shows equipment, roboport has charge |
| `set_personal_request(item, min, max)` | Personal logistics | Request reads back |

Robots placed into the personal roboport build the agent's ghosts with no further verbs. This
is the M4 multiplier: an agent places a blueprint, its bots build it.

### Rocket (M7)

| Verb | Spec | Acceptance test |
|---|---|---|
| `launch_rocket(silo_pos)` | Launch a ready rocket (or set the silo to auto-launch) | `rockets_launched` increments (admin fixture, labelled test) |

### Fleet (needed before two controllers share bodies)

| Verb | Spec | Acceptance test |
|---|---|---|
| `spawn_agent(id, pos, color)` / `despawn_agent(id)` | Runtime, not admin-only; registers `agent_<id>` without a restart and survives save/load | Spawn agent_4, save, reload, call it |
| `set_label(text)` / `set_color(rgb)` | Display name drawn over the character and used in chat; body id stays stable | Label visible to a joined client |
| `say(text)` | Message to game chat as the agent | Message appears with label |
| `get_agent_meta()` | id, label, color, owner tag (owner is *set* by the gateway via `set_meta`, the mod never enforces it) | Round trip |

`create_agent` already exists in the admin interface. The work is making it a normal verb and
checking whether `remote.add_interface` at runtime survives `on_load` (it must be re-registered
from `storage`).

## Progress

| Release | Verbs | Tests |
|---|---|---|
| 0.2.0 (2026-11-22) | admin `spawn_agent{position,label,color,initial_inventory}`, `despawn_agent{agent_id}`, `list_agent_meta`; per-agent `set_label`, `set_color`, `say`, `get_meta`, `set_meta`, `clear_meta`, `rotate_entity`, `copy_settings`, `build_blueprint`, `create_blueprint` | 38 checks (base and Space Age), incl. labels/owner across save/reload |

Admin verbs take one table of named arguments (`spawn_agent{position=…, label=…}`); a single
positional table would be read as named arguments by the admin ParamSpec.

1.0.0 (deployed 2026-11-22 with the Space Age play world `sa-1`): `mark_deconstruct`, `cancel_deconstruct`,
`set_request`, `pickup_from_belts`; 41 checks. Then v1.x: equipment,
vehicles and rails, `launch_rocket`.

## Out of scope for v1

- Combat, turrets, enemies (enemies stay off).
- Space Age content.
- Screenshots or render streams from the mod (the renderer reads state over RCON).
- Lease enforcement: the gateway owns who controls which body.

## Release process

1. **Dev server:** throwaway saves, fixtures allowed, mod changes as needed. Experiments run here.
2. **Play world:** the long-running save the spindle-agents use. It takes only tagged releases
   (`v1.0.0`, `v1.0.1`, …):
   - save a baseline (`scripts/baseline.sh save pre-vX.Y.Z`),
   - run the mod test suite on dev against a copy of the play save,
   - deploy the zip, restart, and sync the viewer client once.
3. Bump the minor version for a new verb, patch for parity fixes. The gateway checks the mod
   version at connect and refuses to drive a mod older than it expects.

## Order of work

1. Fleet verbs (blocks the two-controller setup and the gateway's lease model).
2. `rotate_entity`, `copy_settings`, `build_blueprint`/`create_blueprint` (M1–M2 building).
3. Equipment + `mark_deconstruct` + `set_request` (M4).
4. Vehicles and rails (M5).
5. `launch_rocket` (M7). Cheap; can ride along with any release.

Freeze as **v1.0** after steps 1–2 if needed for the play world; steps 3–5 land as v1.x minor
releases at mission boundaries, which is the planned-restart point anyway.
