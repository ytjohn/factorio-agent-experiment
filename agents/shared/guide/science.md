# Science chains and ratios (game data, this version)

Machine speeds: assembling-machine-1 0.5, assembling-machine-2 0.75; stone furnace 1, steel
furnace 2. A recipe's time is divided by the machine speed. `fac_plan_production` does this for
any target; these are the common ones.

| Product | Recipe | One assembler-1 makes | Notes |
|---|---|---|---|
| red pack (automation) | 5 s: 1 copper plate + 1 gear | 6/min | |
| green pack (logistic) | 6 s: 1 inserter + 1 transport belt | 5/min | |
| gear | 0.5 s: 2 iron plates | 60/min | one gear assembler feeds many |
| copper cable | 0.5 s: 1 copper plate -> 2 cable | 120 cable/min | |
| electronic circuit | 0.5 s: 1 iron plate + 3 cable | 60/min | |
| inserter | 0.5 s: circuit + gear + iron plate | 60/min | |
| transport belt | 0.5 s: gear + iron plate -> 2 belts | 120/min | |

Ratios that matter:
- **Cable : circuit assemblers = 3 : 2** (same machine type). Put cable assemblers right next to
  circuit assemblers and insert cable directly, machine to machine: cable is bulky on belts.
- **Red: 10 packs/min = 2 assembler-1 for packs**, and a gear assembler is barely busy.
- **Green: 10 packs/min = 2 assembler-1 for packs**; the inserter/belt/circuit/gear helpers are
  each a fraction of one machine at that rate, so ONE of each is plenty early on.
- A stone furnace makes 18.75 plates/min (3.2 s per plate).

Layout that works (the science-assemblers template): a row of pack assemblers between an
ingredient belt (one ingredient per lane) and an output belt; inserters from the ingredient belt
into each assembler, and from each assembler onto the output belt; the output belt runs to the
labs, with an inserter from it into each lab. Green ingredients (inserters, belts) come from small
assemblers next to it, by inserter or a short belt.

Labs: every lab needs every pack the current research uses. If labs stop, check WHICH pack is
missing (fac_check_connections says) before touching the feed.
