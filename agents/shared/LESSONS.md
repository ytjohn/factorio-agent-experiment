# Lessons

Shared by every lead, true in any world. Proposed by the leads (`fac_note` kind=lesson) and
curated by the reviewer. Trust these over your own guesses; if one turns out wrong, say so
in a note and the reviewer will retire it.

- **L7** Every belt line needs a terminus that removes items (an inserter into a machine or chest). A line with no terminus backs up, and a line fed from both ends with none recirculates and jams every machine feeding it.
- **L15** A belt ending into the SIDE of another belt puts its items onto the near lane only. It stops only when that lane is full and not moving, which looks like 'the merge doesn't work': check the target lane's contents. A template input that wants one lane (its port note says so) is fed by side-loading onto that lane.
- **L21** Pass a check by building, never by removing working machines. To rebuild something, fac_rebuild_start first and put the replacement up.
- **L30** Labs consume a pack only while every pack the research needs is present: a large red buffer with 0/min consumption means another pack ran out. Check which pack the research needs before touching the red feed.
- **L39** Never lift an electric pole to clear a lane: it powers the inserters around it, and they stall silently (waiting for source or space, not no_power). If a pole must move, place the replacement within reach first.
- **L44** A belt that side-loads into a perpendicular line feeds THAT line's direction, not yours. Placement errors name only the first blocking tile: check the whole span before placing again.
- **L50** A jam can show up machines downstream of its cause: an unfiltered taker on a mixed belt passes junk onward. Trace downstream when a belt jams.
- **L51** Inserter direction names the side it picks up from: dir 8 (south) picks from larger y. Write down pickup and drop sides before rotating, and trace the belt after.
- **L52** Check fac_recipe for the exact ingredient item before priming an assembler: logistic science uses plain inserters, not fast inserters.
- **L53** At the kit depot fac_collect/fac_fetch can fail with 'no chest' beside the chests; use fac_extract with entity=steel-chest, inventory=chest.
- **L54** fac_refuel only takes drills and furnaces; fuel a boiler with fac_insert entity=boiler inventory=fuel.
- **L55** A crash-site spaceship wreck is unmineable: belts can't clear it. Cross it with fac_place_underground (entrance/exit ≤5 tiles apart, placed on plain belt or empty tile — not on an existing underground end).
- **L56** Never walk a body into a dense template (rows of 3x5 steam engines): it can become unpathable and stuck inside holding your whole bill of materials, unable to reach any ghost. Approach big blocks from the street and build in batches so bodies stay outside the footprint.
- **L57** fac_place_pipe fails partway and leaves several separate fluid systems; re-running it onto those tiles never joins them. Clear every pipe/pipe-to-ground in the corridor first (fac_pickup each), then lay one run end to end.
- **L58** Check whether a 'missing' template part already exists before chaining a place: a placement refused with 'Cannot place entity' when the entity already stands on the tile means someone built it while you worked — just skip that step instead of aborting the chain.
- **L59** place_pole_line lays SMALL poles only and fails on missing smalls even when you hold big poles; for a long trunk use explicit place_many with big poles every ~28 tiles instead.
- **L60** A goto that is already at its destination completes instantly and does not run its then-chain: start the chain with the real work tool.
