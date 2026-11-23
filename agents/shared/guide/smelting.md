# Smelting

- A stone furnace makes 18.75 plates/min; a steel furnace twice that. Iron ore and copper ore
  each smelt 1:1 to plates; steel is 5 iron plates -> 1 steel (16 s).
- An electric mining drill mines 30 ore/min (0.5/s); a burner drill 15/min. So 1 electric drill
  feeds about 1.6 stone furnaces.
- **Simple and good early:** drills drop straight into furnaces (one furnace per drill output),
  and an inserter takes plates out into a chest or onto a belt.
- **A smelting row (later):** ore on one lane and coal on the other of a feed belt; inserters load
  each furnace from it; inserters unload plates onto an output belt between two rows of furnaces.
  The smelter-row template is exactly this (48 furnaces, ~150 plates/min when full).
- Every plate belt must **end** in something that takes plates off (an inserter into a chest or a
  machine); a belt nothing empties backs up every furnace and drill behind it.
- Separate ores: iron and copper never on the same belt into furnaces.
- Before adding furnaces, check the planner: is the plate short, or is something downstream?
