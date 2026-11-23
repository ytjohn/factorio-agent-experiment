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
