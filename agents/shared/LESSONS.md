# Lessons

Shared by every lead, true in any world. Proposed by the leads (`fac_note` kind=lesson) and
curated by the reviewer. Trust these over your own guesses; if one turns out wrong, say so
in a note and the reviewer will retire it.

- **L1** When labs stop, check which science pack is missing before touching the feed; filtered inserters in a lab feed are deliberate. Never put non-science items into a lab-feed chest.
- **L2** When many electric machines across the base show no_power at once, check the boiler/fuel supply first — a single dead boiler looks like dozens of unrelated machine failures.
- **L3** A body can fail no_path through a corridor that looks walkable: a 1x1 entity opposite a 3x3 one narrows the lane too much. Move or remove the small blocker, or route around.
- **L5** Chests and inserters can't be hand-placed on resource-ore tiles ("Cannot place entity" with no reason given). Use fac_find_spot, or place via ghost/template/plan builds which are allowed on ore.
- **L6** The connection checker can miss a reversed inserter when both ends are valid entities (e.g. chest-to-assembler either way looks fine); verify an inserter's facing/direction directly when items seem to flow the wrong way.
- **L7** Every belt line needs a terminus (inserter into a chest or machine) that removes items. A line fed from both ends with no terminus recirculates and jams every machine feeding it. Also: chests/inserters can't be placed on ore tiles — route ore onto a belt to machines on clear ground.
- **L8** When a build's middle section is structurally broken (e.g. walled in on both sides, no terminus possible), stop micro-fixing it — retire that area and rebuild from a plan/template instead.
- **L9** If a mission criterion is met in one window but open again next, its feed is intermittent (hand-fed or buffered) rather than belt-fed. Treat a one-time pass as a warning, not done, and fix the feed to be continuous.
- **L12** Before feeding any belt line, verify what its terminus actually consumes (not just what feeds it) — misreading a middle belt's direction can mean feeding ore into what is actually a plate-output line for a long time undetected.
- **L13** An inserter's direction (dir) is the side it PICKS UP from; it drops on the opposite side. Verified on all 124 inserters in the base (2026-11-22).
- **L14** fac_place_belt flows from the first waypoint to the last. A belt already on a tile is rotated to fit (placing over it never turned it); check WRONG_DIRECTION in the result.
- **L15** A belt ending into the SIDE of another belt (side-loading) does transfer: its items go onto the near lane of the other belt. It stops only when that lane is full and not moving, which looks like 'the merge doesn't work'. Check the target lane's contents (fac_entities / check_connections contamination): a lane packed with the wrong item (e.g. science packs on a copper line) blocks every join into it. Verified at (29.5,-30.5) and (34.5,-87.5), 2026-11-23.
- **L16** Inserter dir = the side it picks up from (north = smaller y). Work out the pick tile from coordinates and read the placement warnings; a 180° flip makes it drain the machine it should feed.
- **L17** Underground belts: build a pair with fac_place_underground (entrance, exit). Two undergrounds placed with fac_place are two entrances and pass nothing. fac_trace_belt follows underground pairs and names an entrance with no exit (fixed 2026-11-23).
- **L18** Before picking up a loader that jams a belt, plan its replacement the same session: removing a coal loader that packed an ore lane also cut the row's only fuel supply.
- **L19** fac_trace_belt's run "direction" describes the run's geographic span (which way the tiles extend), NOT the belt facing — belt facing is the entity's dir value. Before rotating tiles to "fix a reversal", read the tiles' dir with fac_entities: I rotated 6 correct trunk tiles backwards (facing away from the taker) and had to revert all 6.
- **L20** A "belt line: nothing takes items off it" warning repeated after EVERY placement is CURRENT, not stale — it found a reversed terminus inserter that was picking from an empty chest instead of the belt end it sat beside. Verify pick tiles by coordinates: dir = pick side (0=north=SMALLER y, 4=east, 8=south, 12=west), drop is opposite; remember y grows south, so -126.5 is SOUTH of -127.5 — negative-y comparisons invert intuition.
- **L21** Pass a check by building, never by removing working machines. A hand-fuelled furnace still makes plates; picking it up improves the fuel number and cuts the factory's output. Session 12: 32 working furnaces (the iron column feeding science, the west copper cluster) were removed to pass a fuel check and copper fell to 0/min. To rebuild something, fac_rebuild_start first and put the replacement up.
- **L22** fac_fetch pulls from the NEAREST chest, even one you just stocked; use fac_collect on a named chest to take from a specific one.
- **L23** fac_place_belt flows from the FIRST waypoint to the LAST: list waypoints in flow order, source first. With y growing south, "from the buffer to the row" means the LAST waypoint has the LARGER y — I listed them backwards and built a 17-belt lane flowing the wrong way.
- **L24** Two 3x3 machines facing each other across a 1-tile slot trap bodies permanently (no_path). Leave 2+ tiles between machines.
- **L25** Before hand-feeding a machine, fac_recipe its recipe: a rejected insert may just mean the item is not an ingredient.
- **L26** Recipes here can differ from vanilla (logistic-science-pack = 1 belt + 1 inserter, no gears): fac_recipe before hand-feeding a machine.
- **L27** fac_scoop takes the FRONT items of a belt, including valid stock ahead of junk. Sweep sparingly and return valid items to their chest.
- **L28** Don't filter furnace-feed inserters on a mixed ore+coal belt: the coal they pick up is their own furnace's fuel.
- **L29** fac_smelt targets the NEAREST furnace; if that furnace stalls (no_ingredients / full output) the job aborts mid-way — its error names the furnace, and partial plates sit in that furnace's output. Read the error's furnace field, collect the finished plates from it (fac_collect position), and re-run smelt; don't assume the smelt failed empty.
- **L30** Labs consume red only while green is present (logistics-2 needs both): a large red buffer with 0/min consumption means the OTHER pack ran out — check which pack the research needs before touching the red feed (session 16: 410 red pooled, all 4 labs stalled, on missing green).
- **L31** fac_load_labs loads from the BODY's pocket, not the chest: deliver packs to your own inventory first, then load_labs. And an output unloader's dir flips to INPUT when rotated: rotating (73.5,-99.5) south made it pump packs from the terminus chest back INTO the pack maker (it went full_output); north = machine→chest. Verify any rotate's direction against L13 before walking away.
- **L32** Place/rotate jobs want direction as a string ("west"), not an integer; integer 12 fails validation. Coordinates are .5 tile centres: integers get snapped.
- **L33** fac_load_plan seeds only from the body's pocket: bring ore and run load_plan(ore_per_side=N), then bring coal and run it again for coal hoppers and inserter fuel.
- **L34** A row-loader that picks from a chest and drops onto a belt must stand off the belt row: chest on its pick side, belt on its drop side. If every off-row spot is ore (L5), build it as a ghost.
- **L35** L5 blocks hand-placement on ore, not rotation: turn an existing loader with fac_rotate to make it a chest→belt unloader, then verify its dir with fac_entities.
- **L36** An inserter and unloader sharing a tile column can loop items: check the inserter's dir (pick side) so it takes from the machine, not the output chest.
- **L37** A dense assembler row leaves no free tile for buffer chests or loaders: plan feeds machine-to-machine or leave a gap when laying out the row.
- **L38** A shared lab-feed chest with per-item filtered inserters jams: if one pack type overflows the chest, the other filter can't deposit and labs starve of it. Cap or drain the overflowing pack.
