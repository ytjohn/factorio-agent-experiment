# Lessons

Shared by every lead, true in any world. Proposed by the leads (`fac_note` kind=lesson) and
curated by the reviewer. Trust these over your own guesses; if one turns out wrong, say so
in a note and the reviewer will retire it.

- **L1** When labs stop, check which science pack is missing before touching the feed; filtered inserters in a lab feed are deliberate. Never put non-science items into a lab-feed chest.
- **L2** When many electric machines across the base show no_power at once, check the boiler/fuel supply first — a single dead boiler looks like dozens of unrelated machine failures.
- **L3** A body can fail no_path through a corridor that looks walkable: a 1x1 entity opposite a 3x3 one narrows the lane too much. Move or remove the small blocker, or route around.
- **L5** Chests and inserters can't be hand-placed on resource-ore tiles ("Cannot place entity" with no reason given). Use fac_find_spot, or place via ghost/template/plan builds which are allowed on ore.
- **L6** The connection checker can miss a reversed inserter when both ends are valid entities (e.g. chest-to-assembler either way looks fine); verify an inserter's facing/direction directly when items seem to flow the wrong way.
