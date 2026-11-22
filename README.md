# FV Embodied Agent — local Factorio 2.1 fork

Version 0.1.4. Requires Factorio 2.1.24 or newer in the 2.1 series.
The original 0.1.3 archive is preserved as the first Git commit. This fork has not
been published to GitHub or the mod portal. Spindle and chat are out of scope.

## Install and try

1. Close Factorio. Move old `fv_embodied_agent` ZIPs and extracted copies out of
   your active mods directory. Keep them elsewhere if desired.
2. Copy `fv_embodied_agent_0.1.4.zip` into the active mods directory **without
   extracting or repacking it**. Enable it and start a fresh test map.
3. Open the console and create three characters:

```lua
/c game.print(helpers.table_to_json(remote.call("agent", "create_agents", 3)))
```

These commands use Factorio's scripting console, which disables achievements for
the save; use a test map. Repeat the command if Factorio asks for confirmation.
The returned array contains the actual IDs and interface names. On a fresh map
they are `agent_1`, `agent_2`, `agent_3`. Agents share the player force and have
red, green, blue labels. They spawn near the origin. Creation is explicit: the
mod does not automatically add characters or items to your game.

Inspect them:

```lua
/c game.print(helpers.table_to_json(remote.call("agent", "list_agents")))
```

Walk agent 1 to a nearby open point (change coordinates for your map):

```lua
/c game.print(helpers.table_to_json(remote.call("agent_1", "walk_to", {x=10,y=10})))
```

Give agent 1 a few test materials, craft, and inspect:

```lua
/c remote.call("admin", "add_items", 1, {["iron-plate"]=20,["wooden-chest"]=2})
/c game.print(helpers.table_to_json(remote.call("agent_1", "craft_enqueue", "iron-gear-wheel", 2)))
/c game.print(helpers.table_to_json(remote.call("agent_1", "inspect", true)))
```

The optional Admin API mod setting must be enabled for `add_items` (upstream
default: enabled). Normal actions use their own inventories and reach checks.
Save and reload the map, list agents again, then control each interface.

## Lifecycle API

- `remote.call("agent", "create_agent")`: create a new unique agent.
- `remote.call("agent", "create_agents", 3)`: add three agents; existing ones stay.
- `remote.call("agent", "create_agents", {count=3, initial_inventory={["iron-plate"]=10}})`:
  named options, starting inventory per agent.
- `remote.call("agent", "destroy_agents", {2})`: delete only agent 2, report results.

IDs increase monotonically and survive reloads; deleting an agent does not reuse
its ID. Existing saves without an ID counter derive the next ID from stored agents.
Batch count must be an integer from 1 to 100. Three is the tested use case.

## Build and automated tests

Python 3 standard library only. The Factorio headless binary is not included.
Run from this source directory:

```bash
python3 build.py ./dist
python3 tests/run.py /path/to/factorio/bin/x64/factorio --runtime /tmp/fv-base-test --zip ./dist/fv_embodied_agent_0.1.4.zip
python3 tests/run.py /path/to/factorio/bin/x64/factorio --runtime /tmp/fv-space-test --zip ./dist/fv_embodied_agent_0.1.4.zip --space-age
```

Use a dedicated empty runtime directory: the runner owns its mod list, scenario,
configuration and test saves. The Space Age test requires expansion data.
It runs `--test-scenario`, then a localhost-only, unlisted dedicated server to
write a save, stops that server, and runs `--test-save` against the saved game.
Runtime logs include `test.log`, `server-test.log`, and `reload-test.log`.

Coverage: three distinct characters; independent movement; batch creation;
invalid batch input; named optional arguments; recipe enumeration/configuration;
machine inventory transfers; pipe neighbour serialization; mining; crafting;
placement direction; chest pickup; failed paths; character death during pathfinding;
saving/reloading three agents, their interfaces, inventory and ID allocation.

This is an initial compatibility test build. GUI appearance, human multiplayer
joining, complex factories, cross-surface play, quality-preserving item transfers,
and every upstream API method have not been exhaustively tested. Async actions
retain the upstream UDP notifications; they require `--enable-lua-udp PORT` and a
listener on the same host if used. No external bridge is needed for console tests.

## Original loading failure

The installed 0.1.3 ZIP had eight entries: only top-level files and empty source
folders. The supplied original archive had the source modules. The build script
recursively includes all mod files and validates ZIP integrity. See NOTICE.md
inside the mod for attribution and the original archive fingerprint.
