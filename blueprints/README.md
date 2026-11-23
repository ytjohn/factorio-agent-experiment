# Template library

Tested layouts the agents build instead of designing (`fac_templates`, `fac_place_template`).
One TOML file per template:

```toml
name = "smelter-row"                 # what agents pass to fac_place_template
title = "One line"
size = [56, 11]                      # tiles, width x height
description = """What it does, what it needs (power, fuel), how fast."""
string = "0eN…"                      # a Factorio blueprint string (one blueprint, not a book)

[[ports]]                            # where belts come in or go out
name = "ore-in"
x = 56.5                             # tile centre, from the template's top-left corner
y = 5.5                              # (outside the block: the tile a belt must reach)
flow = "west"                        # the direction the belt on that tile flows
carries = ["iron-ore or copper-ore"]
note = "free text for the agent"

[power]                              # a pole inside the block; one within 7 tiles powers it
x = 47.5
y = 1.5
note = "…"
```

To add one: build or design it in game, copy its blueprint string, and write the ports by
looking at where the belts enter and leave. Templates are placed facing as drawn (no rotation
yet). Placing one clears trees, rocks and items on the ground in its footprint first. The placement rule is in `scripts/templates.py`.

Current: `science-assemblers` and `smelter-row`, both from the user's starter blueprints
(`starter-blueprints.txt`).

`agents/` holds templates the leads saved with `fac_save_template` from their own builds. The
gateway saves one only when at least half the machines in the area are working and nothing in it
is unbuilt; each file records who saved it and the machine count at the time (`verified`). A
lead may overwrite its own (`replace`), never a human's or the other lead's.
