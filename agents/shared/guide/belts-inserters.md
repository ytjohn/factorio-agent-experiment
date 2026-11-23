# Belts and inserters: the mechanics that cause most mistakes

Belts
- A yellow belt carries 15 items/s (900/min), two lanes of 7.5/s.
- Side-loading: a belt joining another from the side puts its items on the NEAR lane only. That
  is how you put two items on one belt (one per lane).
- Underground belts span up to 4 tiles between entrance and exit (max distance 5).
- **Every belt line needs an end that takes items off** (an inserter into a chest or machine).
  A belt that just stops fills up, and everything that feeds it stops.
- A closed loop with no exit circulates forever: give it a sink.
- Never let a belt carry items nothing downstream can use (stone on a science belt blocks it).

Inserters
- An inserter picks up from one side and drops on the opposite side. It shows which: the claw
  end is where it drops. In this API an inserter's direction is the side it picks up from.
- It drops into a machine, a chest, or onto a belt (onto the far lane of the belt).
- Burner inserters need fuel; electric ones need a pole.
- Long-handed inserters reach 2 tiles: pick from or drop to a belt one tile further away.
- Filters (white list) make an inserter move only some items: used deliberately, e.g. one
  inserter for red packs and one for green out of a mixed chest. Don't remove a filter you
  didn't set.
- Machine to machine works: an inserter between a cable assembler and a circuit assembler moves
  cable directly, no belt needed.

After building anything: read `connections` in the job result.
