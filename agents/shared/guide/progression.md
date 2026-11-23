# Progression: what to do next, and why

The game moves forward by **research**; research eats **science packs**; every pack is a chain of
intermediate products. So the question is never "more iron?" but "what is the science chain short
of?" (`fac_plan_production` answers it with numbers). The rocket needs 29 techs (red, green and
blue science only, in this Space Age world).

Phases, each with its mission (fac_progress):
1. **Burner start (M0).** Burner drills into stone furnaces, coal drills fuelling each other, steam
   power, two labs, research automation. Done.
2. **Automated red science (M1).** Assemblers make gears and red packs; inserters and belts move
   them to the labs. Electric mining drills replace burners where you can. Red needs little
   metal: 10 red/min is 20 iron + 10 copper per minute.
3. **Red + green (M2).** Green packs need inserters and transport belts, so the chain grows:
   copper cable -> electronic circuits -> inserters; gears -> belts and inserters. Build the chain
   next to the pack assemblers, fed by inserters directly where you can. Research steel and
   automation-2 (assembling-machine-2 is 1.5x faster).
4. **Oil and blue (M3).** Pumpjacks, a refinery, chemical plants (plastic, sulfur); advanced
   circuits and engine units. Plate demand jumps here (about 200 iron + 100 copper per minute for
   10 of each pack): this is when big smelting rows (the smelter-row template) pay off.
5. **Robots, rocket intermediates, silo (M4-M7).**

Rules that hold the whole way:
- **Automate what bodies carry.** Hand-feeding something every few minutes is the next thing to
  belt or insert.
- **Build what the bottleneck needs, not what is easy.** Don't add to a surplus.
- **Keep research queued** that uses every pack you make, or packs pile up unused.
- **Copy what works.** A working block becomes a template (fac_save_template); the next one is a
  copy, not a new design.
