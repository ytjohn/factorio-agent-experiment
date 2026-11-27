# Origins: the mod, the dev server and the first experiments (2026-11-21/22)

The project's first handoff, kept as written: how the mod was rescued and ported to Factorio 2.1, the dev
server, RCON, the mod's raw remote API and its test runner. For the project as it is now, start with
[DEVELOPMENT-HANDOFF.md](../DEVELOPMENT-HANDOFF.md). Paths in the text are relative to the repo root.

## Purpose and priorities

Build embodied agents that inhabit a shared Factorio world: visible engineer characters with persistent identities, positions and inventories. Eventually 2–3 Spindle agents should work alongside the human player and friends, observe the world, perform ordinary actions, and converse.

The immediate goal is **one understandable, controllable agent**, followed by reliable coordination of three. Spindle is a later integration, not a prerequisite. The first several development rounds should evaluate the mod's interactions using console calls, small deterministic scripts, and recorded observations. Establish what actions really do before adding autonomous planning.

Desired first loop: observe → choose one bounded action → execute → wait or poll → verify the resulting world/inventory state → record outcome. Start with walking, mining a small amount, crafting, placing a chest, and transferring materials. Avoid open-ended factory construction initially.

Current development map has **enemies turned off**, as reported by the user. Preserve that condition. This has not been independently decoded from the save; do not equate it with merely peaceful mode. Combat is outside the first milestone.

## Verified current setup

Project/server root: `/home/ytjohn/projects/factorio-agents`, a git repository (branch `main`). Runtime data under `data/` is ignored except the mod list, mod settings and admin list.

| Item | Current value/location |
| --- | --- |
| Headless installation | `/home/ytjohn/Downloads/factorio/factorio-headless` |
| Engine used for tests | 2.1.24 |
| Launcher | `start-server.sh` in project root |
| Server settings | `server-settings.json` in project root |
| Installed user unit | `/home/ytjohn/.config/systemd/user/factorio-agent-headless.service` |
| Unit source | `factorio-agent-headless.service` in project root |
| Runtime data | `data/` in project root |
| Default loaded save | `data/saves/freeplay-one-with-agents.zip` (the working save; ignored by git) |
| Baselines | `baselines/*.zip` + `.txt` notes, tracked; managed by `scripts/baseline.sh` |
| Mod source | `mod-source/factorio-embodied/` (imported with history) |
| Mods | `data/mods/` |
| Log | `data/factorio-current.log` and the user journal |
| Admin list | `data/server-adminlist.json`, containing `soawesomejohn` |
| Game endpoint | UDP `0.0.0.0:34197`; client can use `127.0.0.1:34197` locally |
| Discovery/auth | LAN advertised, public listing off, account verification on |
| Command access | `allow_commands: "admins-only"` |
| Idle behavior | `auto_pause: false` — the simulation keeps running with no humans connected |
| Autosaves | Every 5 minutes, 5 slots, server only |
| Active game mods | Base plus FV Embodied Agent 0.1.9 (built from `mod-source/`); Space Age/quality/recycler/elevated rails disabled |
| LLM lead | `scripts/lead.py`; Python SDK in `.venv/`; `ANTHROPIC_API_KEY` from Doppler `ytnoc/prd` via `doppler run --only-secrets` |
| External control | RCON on `127.0.0.1:27015` when `.env` sets `RCON_PASSWORD`; client `scripts/rcon.py`. Lua UDP not enabled |

Installed: 1.0.0 (`978fbdc09235cf71fecfef88758bf0186e08a4c97f993c5c3363d6b9b67faf8b`), built from `mod-source/` and deployed 2026-11-22 with the Space Age play world `sa-1` (mod API v1, see `docs/mod-api-v1.md`). Space Age, Quality and Elevated Rails are enabled in `data/mods/mod-list.json`; clients need the Space Age DLC enabled and this mod ZIP; changes in `changelog.txt` and `docs/experiments.md`. The earlier 0.1.4 release was `a5dae4082313577c8a45ecb5815f4aa576b5e8c98644ddd77267da778785b386`. Clients joining from other machines need the same ZIP copied into their mods folder by hand (it is not on the mod portal).

The installed ZIP and a fresh `build.py` output from `mod-source/` have identical file lists and contents. Their SHA256 values differ only because ZIP entry timestamps differ, so compare unpacked contents, not archive hashes, when checking a rebuild against the deployment.

The user confirmed visible red/green/blue agents in the graphical client, moved Agent-1, and then confirmed command access on the dedicated server after adding their username to the admin list. First RCON query (2026-11-21, tick ~79000): three valid agents on force `player`: `agent_1` Agent-1 red at (9.4, 9.4), `agent_2` Agent-2 green at (-8.5, -19.3), `agent_3` Agent-3 blue at (0, 2). Always list agents before creating more.

The service was running on 2026-11-21 with no players connected. It was stopped cleanly (save completed), and the result was recorded as baseline `2026-11-21-start` before the settings were changed.

## Operating the server

```bash
systemctl --user status factorio-agent-headless.service
systemctl --user start factorio-agent-headless.service
journalctl --user -u factorio-agent-headless.service -f
systemctl --user stop factorio-agent-headless.service
```

The unit sends SIGINT and allows 120 seconds for clean shutdown. It has `Restart=no` and no `[Install]` section: manual starts, no automatic login/reboot start. The project README documents clean stopping/saving. Confirm the save-completion log and timestamp before replacing or copying a save.

For direct use, stop the service first, then:

```bash
cd /home/ytjohn/projects/factorio-agents
./start-server.sh
```

Do not run the service and a manual instance against the same port/save. Ctrl+C stops a directly launched instance. The launcher supports `FACTORIO_HOME`, `SAVE`, and `PORT` environment overrides and passes additional command-line arguments through to Factorio. It regenerates `data/config.ini` each time; persistent changes belong in the launcher/settings rather than that generated file.

The service always loads the named save, **not automatically the newest autosave**. For recovery, inspect timestamps and choose explicitly, for example with `SAVE=/absolute/path/to/_autosave1.zip` for a manual launch. ### Baselines: starting from a known point

`baselines/` holds known-good saves, tracked in git with a note and SHA256 each. Everything goes through one script, and the server must be stopped:

```bash
scripts/baseline.sh list
systemctl --user stop factorio-agent-headless.service
scripts/baseline.sh save NAME "what this state is"     # snapshot the working save
scripts/baseline.sh restore NAME                       # back up working save to data/saves/backups/, copy NAME into place
systemctl --user start factorio-agent-headless.service
```

The script refuses to run while the service, or a manual server from this directory, is active. It also refuses to overwrite an existing baseline name. Never point `SAVE=` at a file in `baselines/`: the server saves over whatever it loaded. `2026-11-21-start` is the map as handed off. Take a new baseline after each experiment that produces a state worth returning to. Use disposable maps for destructive tests.

After editing the unit source, copy it to the installed location and run `systemctl --user daemon-reload`. Editing only `server-settings.json` needs a server restart, not daemon-reload. A service restart disconnects clients: coordinate it with the user.

### Pausing

Idle pause is off (`"auto_pause": false`, set 2026-11-21) so agents can act with no human connected. While the server runs, the world advances and autosaves into the working save. Stop the service when it isn't needed, and restore a baseline to get back to a known state. To re-enable pausing, change only that field and restart; don't replace the rest of the settings file.

Use the installed version's `data/server-settings.example.json` as authority. Its key is `auto_pause`; older web advice mentioning `--no-auto-pause` is not the configuration to copy here. The separate `auto_pause_when_players_connect` setting concerns joining players, not empty servers.

Embodied agents are Lua character entities, not connected multiplayer players. Their presence and an RCON connection do not substitute for disabling idle pause. When a script times out, inspect whether game ticks are advancing before concluding pathfinding or crafting is broken. `game.tick_paused` is a distinct script-controlled pause and is not the persistent idle-pause setting.

## Source and release locations

The mod source lives at `mod-source/factorio-embodied/`. It was imported with `git subtree add` from the rescue session's `factorio-2.1` branch, so commits `f8cdced` and `485b18f` are part of this repo's history. Edit, build and test there:

```bash
cd mod-source/factorio-embodied
python3 build.py ./dist          # dist/ is gitignored
```

To deploy, stop the server, copy the built ZIP into `data/mods/` (replacing the old version, with no extracted duplicates), restart, and update the client's mod to the same version.

The original rescue artifacts remain as a read-only historical reference. They are no longer the working copy:

`/home/ytjohn/Documents/Codex/2026-11-21/referenced-chatgpt-conversation-this-is-an/outputs/`

- `fv_embodied_agent_0.1.4.zip`: installable mod, copy intact to a mods directory.
- `factorio-embodied-source.zip`: extracts `factorio-embodied/`, containing source, `.git`, build script, test runner, test logs and documentation.
- `verification.txt`: concise test results.
- `SHA256SUMS`: archive checksums.

Original working Git repository:

`/home/ytjohn/Documents/Codex/2026-11-21/referenced-chatgpt-conversation-this-is-an/work/fork`

Branch: `factorio-2.1`.

- `f8cdced`: original 0.1.3 archive import.
- `485b18f`: 2.1 port and independent persistent agents.

Do not edit the old fork; it is superseded by `mod-source/`. No GitHub fork or mod portal release has been published.

### What was changed in 0.1.4

| Area | Files and changes |
| --- | --- |
| Compatibility metadata | `info.json`: version 0.1.4, Factorio 2.1, base >= 2.1.24 |
| Inventories | `entity_ops.lua`, `reachability.lua`, `EntityInterface.lua`, `serialize.lua`: removed assembler/furnace enum names replaced with `crafter_*` IDs |
| Recipes | `crafting.lua`, `EntityInterface.lua`: support `categories` arrays instead of removed `category`; recipe output retains first `category` plus full `categories` |
| Fluids | `utils/serialize.lua`: replace removed `fluidbox` access with `fluidbox_neighbours`; positional grouping is not a fluid-flow direction calculation |
| Mining | `mining.lua`: use independent/shared product probability fields |
| Multiple agents | `game_state/Agents.lua`: monotonic stored IDs, fallback scans older saved agents, `create_agents(count)` batch API, cycling red/green/blue colors |
| Lifecycle correctness | validate initial items before side effects; roll back failed batches; report deletion success/errors correctly |
| Optional arguments | `utils/ParamSpec.lua` and admin wrapper preserve nil slots and argument counts in named/positional calls |
| Failed path requests | clear pending action and emit failure; guard against a character dying during pathfinding |
| Placement | pass requested direction into entity creation |
| Packaging/testing | recursive `build.py`, actual headless scenario and save/reload tests, provenance notice, README and changelog |

The original missing `utils.utils` error came from the **installed** ZIP: eight entries, with empty source directories. The original uploaded archive contained all required modules. Replacing module names was not the fix. Always package recursively. Remove old/extracted duplicate copies from the active mods directory and keep client/server mod versions aligned.

Attribution: upstream author metadata is FactoryVerse Contributors, mod portal publisher harsooo. The portal labels the mod MIT; the original archive contained no license/copyright file. `NOTICE.md` preserves provenance without inventing a notice. Keep that metadata in subsequent work.

## How the mod works

This is a Factorio Lua mod, not a Spindle plugin or a collection of bot game clients.

- `control.lua` loads modules, registers remote interfaces and combines event handlers.
- `Agent.lua` owns each character, identity, rendering labels, activity state and message queue. It registers its metatable for persistence.
- `storage.agents` holds agents in the save; `storage.next_agent_id` tracks allocation. Save/reload restores interfaces.
- `game_state/Agents.lua` handles lifecycle and tick processing.
- `agent_actions/*.lua` provide walking/pathfinding, mining, crafting, placement, inventories, research and observations.
- `agent_actions/RemoteInterface.lua` is the authoritative callable-method registry and parameter description. `EntityInterface.lua` wraps entity operations.
- `utils/udp.lua` formats asynchronous notifications. `game_state/Notifications.lua` handles additional events.

External programs call Factorio console Lua through RCON, which in turn invokes `remote.call`. `remote` is an in-game interface registry; it is not a network protocol. RCON commands should print serializable results using `rcon.print(helpers.table_to_json(...))`. In the interactive client use `game.print(...)`.

Walking, mining and crafting enqueue actions and return an `action_id`; returned/queued is not the same as completed. Poll `inspect(true)`, position and inventory for the first experiments. Later, consume UDP notifications and reconcile them with observed state.

Default notification destination is localhost UDP 34202. The engine requires `--enable-lua-udp PORT` to enable Lua networking; that argument is the engine's bind port, while 34202 is the listener's destination port. Pick distinct free ports and verify packet delivery. The sender currently omits the optional `for_player` argument; consider server-only sending (`0`) before a multiplayer bridge deployment. Official helper semantics: https://lua-api.factorio.com/latest/classes/LuaHelpers.html#send_udp

RCON is configured. `.env` in the project root (gitignored, mode 600; template in `.env.example`) holds `RCON_PASSWORD` and `RCON_PORT`. `start-server.sh` reads it and adds `--rcon-bind 127.0.0.1:$RCON_PORT --rcon-password ...` only when a password is set. Factorio accepts the password only as an argument, so local users can see it in `ps`; Factorio's own log shows it as `<private>`. Changing `.env` requires a server restart.

```bash
scripts/rcon.py --agent-list
scripts/rcon.py '/sc rcon.print(game.tick)'
scripts/rcon.py '/sc rcon.print(helpers.table_to_json(remote.call("agent_1", "inspect", true)))'
```

Use `/sc` (silent) so commands aren't echoed in game chat. Each invocation opens one connection. No notification (UDP) listener exists yet.

## Driver scripts (project `scripts/`)

| Script | Purpose |
| --- | --- |
| `rcon.py`, `driver.py` | RCON client; Driver with transcript logging and Lua/remote helpers |
| `baseline.sh` | Save/list/restore known-good saves (server stopped) |
| `watch.py` | Put a player's camera on an agent (also in-game `/watch`) |
| `explore_leg.py`, `explorers.py`, `world.py` | Exploration behavior, parallel explorers, world memory (`state/world.json`) |
| `actions.py`, `behaviors.py` | Blocking primitives (mine, craft, place, put/take) and lead behaviors (gather, smelt, build_drill, collect, refuel, deposit, goto) |
| `belts.py`, `layouts.py`, `plans.py` | Belt/inserter observation, layout templates (smelting column), ghost plans |
| `lead.py` | Claude "expedition lead" directing all agents (Doppler key, see E10) |
| `render_map.py` | Schematic maps from game data (`renders/`) |
| `new_world.py` | Fresh play world: map settings in `worlds/<id>/` (enemies off), mods, save, bodies, gateway state; `data/current-save` names it |
| `gateway.py` / `gateway_core.py` / `gateway_client.py` | The gateway (docs/gateway.md) and its Python client |
| `run_controller.sh` | Run a spindle-next controller (`agents/<name>`) with keys from doppler |
| `progress.py` | Mission ladder (`docs/missions.toml`) checked against the live game |
| `tech_path.py` | Remaining research and pack totals to a target tech (default rocket-silo) |
| `e*_*.py`, `snag_repro.py` | Experiment scripts; results in `docs/experiments.md` |

Experiment log and queue: [docs/experiments.md](experiments.md).
Direction: [docs/roadmap.md](roadmap.md) (gateway, controllers, phases), [docs/mod-api-v1.md](mod-api-v1.md) (mod scope and release process), [docs/missions.toml](missions.toml) (mission ladder).

## API quick reference

**Inspect existing agents first:**

```lua
/c game.print(helpers.table_to_json(remote.call("agent", "list_agents")))
/c game.print(helpers.table_to_json(remote.call("agent_1", "inspect", true)))
/c game.print(helpers.table_to_json(remote.call("agent_1", "get_inventory_items")))
/c game.print(helpers.table_to_json(remote.call("agent_1", "get_reachable")))
```

The client user must be an admin. `/admins` confirms access. Script commands disable achievements for that save and may need to be repeated once to acknowledge the warning.

**Lifecycle:**

```lua
remote.call("agent", "create_agent")
remote.call("agent", "create_agents", 3)
remote.call("agent", "create_agents", {count=3, initial_inventory={["iron-plate"]=10}})
remote.call("agent", "destroy_agents", {2})
```

Creation adds agents; it does not mean “ensure a total of three.” IDs are never reused by normal deletion. Use returned `interface_name` values, not assumed IDs. Agents share the `player` force by default; unique forces are optional but are unnecessary for early cooperation tests. Creation is explicit, not automatic on map load.

**Small actions, using coordinates/items appropriate to the current scene:**

```lua
remote.call("agent_1", "walk_to", {x=10,y=10})
remote.call("agent_1", "mine_resource", "iron-ore", 2)
remote.call("agent_1", "craft_enqueue", "iron-gear-wheel", 2)
remote.call("agent_1", "place_entity", "wooden-chest", {x=12.5,y=10.5})
remote.call("agent_1", "put_inventory_item", "wooden-chest", {x=12.5,y=10.5}, "chest", "iron-plate", 2)
remote.call("agent_1", "take_inventory_item", "wooden-chest", {x=12.5,y=10.5}, "chest", "iron-plate", 2)
```

Use the actual position returned by placement; the engine may snap coordinates. Inventory methods are publicly named **put_inventory_item** and **take_inventory_item**, despite underlying implementation names `set_inventory_item` / `get_inventory_item` and older portal examples. Agent methods generally take positional arguments directly; named normalization is implemented for the lifecycle/admin wrapper, not universally.

Other useful calls: `stop_walking`, `stop_mining`, `craft_dequeue`, `get_position`, `get_recipes`, `inspect_entity`, `get_placement_cues`, `set_entity_recipe`, `pickup_entity`. Read their registry entries before guessing signatures. `factorio_verse_docs.get_all_methods` and `get_method_schema` expose parameter specifications. `inspect_state` returns raw debugging state with Lua objects and should not be treated as a stable JSON bridge response.

The optional `admin` interface provides `add_items`, `clear_inventory`, `unlock_technology`, `set_crafting_speed`, `get_agent_state`. It is controlled by the mod's Enable Admin API setting (upstream default true). Use these to prepare explicit test fixtures; keep normal agent actions grounded in inventory and reach rather than giving a planner unrestricted script execution.

## Verification and development workflow

From `mod-source/factorio-embodied/`:

```bash
python3 build.py ./dist
python3 tests/run.py /home/ytjohn/Downloads/factorio/factorio-headless/bin/x64/factorio --runtime /tmp/fv-base-test --zip ./dist/fv_embodied_agent_0.1.4.zip
python3 tests/run.py /home/ytjohn/Downloads/factorio/factorio-headless/bin/x64/factorio --runtime /tmp/fv-space-test --zip ./dist/fv_embodied_agent_0.1.4.zip --space-age
```

Use dedicated test runtime directories: the runner owns their configuration, mods, scenario and saves. It uses `--test-scenario`, launches a localhost-only unlisted server to produce a real save, then uses a separate `--test-save` process. It stops its own server. Local socket access is necessary for the save/reload phase. It does not use the live development map.

The exact delivered ZIP passed base and Space Age 2.1.24 checks for distinct agents, simultaneous independent walking, crafting, mining, machine recipes and transfers, pipe serialization, placement direction, pickup, invalid batches, optional parameters, path failure/death handling, and save/reload of three agents with interfaces/inventory/ID allocation. Test logs are included in the source archive.

These checks establish a starting point, not exhaustive correctness. No quality-preserving transfers, full factory construction, cross-surface behavior, planner, chat, UDP listener or Spindle integration was validated. Human client screenshots confirmed visible characters; an automated graphical multiplayer join test was not performed.

## Proposed next experiments (not implemented)

Superseded by the live queue in [docs/experiments.md](experiments.md); the list below is the original outline.

1. **Observe only.** List current agents, inspect one, record position/inventory/reachable entities and game tick. Establish a small machine-readable transcript format.
2. **Single movement.** Choose a nearby empty location. Record acceptance, elapsed ticks, final distance, and completion. Try unreachable destinations and cancellation while pathfinding is pending.
3. **Inventory loop.** Start with a measured inventory; mine two ore, craft two gears from supplied plates, place a chest, put/take items. Verify conservation and actual final position after each step.
4. **Lifecycle.** Save, restart, list interfaces, continue controlling the same agent. Test invalid/dead characters, deleting one while preserving others, and fresh allocation.
5. **Small external driver.** Enable local RCON; expose a narrow list of operations. Begin with deterministic scripts, polling and explicit timeouts. Add UDP only after checking its message contract.
6. **First planning loop.** Give one agent a bounded task with a step budget, stop condition, progress checks and a readable action trace. Compare intended and observed outcomes over many rounds.
7. **Three-agent coordination.** Use per-agent queues, avoid overlapping work, test competing access to the same chest/resource, and verify independent failures.
8. **Spindle and chat later.** Once the operation contract is stable, adapt it to Spindle tools, persistent identities/memories, human chat events and agent responses.

Log observations and lessons after each round. Prefer one meaningful behavior at a time over adding many tools around assumptions.

### Specific follow-up risks to investigate

- New path failures use `status="failed"`, but `utils/udp.lua` only attaches detailed `result`/`success` for certain statuses. Inspect/fix the failure notification contract before relying on UDP for action outcomes. This was identified during handoff writing and has not been changed.
- Upstream `stop_walking` checks current physical walking and can reject cancellation while a path request is merely pending. Test it before treating cancellation as reliable.
- Action IDs are based on action name, game tick and agent ID; repeated same-type calls in one tick can collide. Initially serialize actions per agent and later define a stronger request identity if needed.
- Several paths use `game.surfaces[1]`; begin on Nauvis/the first surface.
- Some transfer/query routines flatten item names/counts and may lose quality or other stack metadata. Keep early tests to normal-quality items.
- Schema descriptions and portal examples can lag implementation. Confirm signatures against the local registry and actual tests.
- Overlapping labels on nearby agents are cosmetic; visible in the user's screenshot and not fixed.

## Documentation pointers

Prefer the installed engine version's bundled documentation and source over snippets for older Factorio versions.

- Local API documentation: `/home/ytjohn/Downloads/factorio/factorio/doc-html/index.html`.
- Machine-readable runtime/prototype APIs: `runtime-api.json` and `prototype-api.json` in that same directory. These shipped with 2.1.24.
- CLI authority: `/home/ytjohn/Downloads/factorio/factorio-headless/bin/x64/factorio --help`.
- Server settings template: `/home/ytjohn/Downloads/factorio/factorio-headless/data/server-settings.example.json`.
- Runtime API: https://lua-api.factorio.com/latest/index-runtime.html — latest currently points to 2.1.25, so check version differences.
- Lifecycle and persistence: https://lua-api.factorio.com/latest/auxiliary/data-lifecycle.html
- Mod packaging: https://lua-api.factorio.com/latest/auxiliary/mod-structure.html
- Entity actions: https://lua-api.factorio.com/latest/classes/LuaEntity.html
- Character/control operations: https://lua-api.factorio.com/latest/classes/LuaControl.html
- Pathfinding/surfaces: https://lua-api.factorio.com/latest/classes/LuaSurface.html
- Remote interfaces: https://lua-api.factorio.com/latest/classes/LuaRemote.html
- Helpers/JSON/UDP: https://lua-api.factorio.com/latest/classes/LuaHelpers.html
- Console/admin commands: https://wiki.factorio.com/Console
- Multiplayer/server overview: https://wiki.factorio.com/Multiplayer
- 2.1 breaking changes: https://wiki.factorio.com/Version_history/2.1.0
- Upstream portal: https://mods.factorio.com/mod/fv_embodied_agent
- Historical source link: https://github.com/hrshtt/FactoryVerse/tree/main/src/fv_embodied_agent — availability is not guaranteed; the local archive is the reproducible baseline.

## First actions for a fresh coding session

Read this handoff and the project README. Inspect service status, current settings and recent logs. Locate or unpack the source Git repository and read its README, tests and remote-interface registry. List existing agents through an authorized client before creating more. Agree on one small experiment, note which baseline it starts from, and use a disposable test map when appropriate. Do not assume RCON, UDP, Spindle or chat already exists.
