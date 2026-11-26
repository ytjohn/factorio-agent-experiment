#!/usr/bin/env python3
"""The starter kit for a playbook phase: every item its block templates are built from, the steam power block,
mining and pipes, plus the research the phase's machines need (an assembler only takes an unlocked recipe).

  .venv/bin/python scripts/kit.py [--phase 1] [--mining 0.25] [--write]

The kit is a cheat on purpose (the user, 2026-11-26): it tests whether the agents can build Nilaus's base from
his templates, not whether they can bootstrap. Everything after the phase is earned: the phase's mall and labs
make what comes next. --mining sizes the drills as a share of what the phase's furnaces can smelt at full
speed (Phase 1's 528 stone furnaces would take ~330 electric drills); the leads add more as the base grows.
--write saves blueprints/playbook/kit-phase<N>.json (items, research), read when the world is set up.
"""

import argparse
import json
import math
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import playbook as PB  # noqa: E402
import templates as TP  # noqa: E402
from driver import Driver  # noqa: E402

FURNACE_ORE_PER_S = {"stone-furnace": 1 / 3.2, "steel-furnace": 2 / 3.2}   # iron/copper plate: 3.2 s at speed 1/2
DRILL_ORE_PER_S = 0.5                                                      # electric mining drill
EXTRA = {   # off-template parts: water, power to the blocks, ore to the smelting ports
    "offshore-pump": 2, "pipe": 20, "pipe-to-ground": 40, "big-electric-pole": 60,
    "transport-belt": 2000, "underground-belt": 100, "splitter": 40,   # ore feeds: 100-250 tiles per line on sa-2
}

TECH_LUA = """
local want=helpers.json_to_table([==[{recipes}]==])
local unlock={{}}
for n,t in pairs(prototypes.technology) do
  for _,e in pairs(t.effects or {{}}) do if e.type=='unlock-recipe' and want[e.recipe] then unlock[e.recipe]=n end end
end
local need={{}} local todo={{}}
for r,t in pairs(unlock) do todo[#todo+1]=t end
while #todo>0 do local t=table.remove(todo) if not need[t] then need[t]=true
  for p,_ in pairs(prototypes.technology[t].prerequisites) do todo[#todo+1]=p end end end
local enabled={{}} for r,_ in pairs(want) do local p=prototypes.recipe[r] if p and p.enabled then enabled[#enabled+1]=r end end
local o={{}} for t,_ in pairs(need) do local u={{}} for _,i in pairs(prototypes.technology[t].research_unit_ingredients) do u[#u+1]=i.name end
  o[#o+1]={{tech=t,units=u,count=prototypes.technology[t].research_unit_count,trigger=prototypes.technology[t].research_trigger and prototypes.technology[t].research_trigger.type or nil}} end
local missing={{}} for r,_ in pairs(want) do if not unlock[r] and not (prototypes.recipe[r] and prototypes.recipe[r].enabled) then missing[#missing+1]=r end end
rcon.print(helpers.table_to_json({{techs=o,unlocked_by=unlock,missing=missing}}))
"""

PLACEABLE_LUA = """
local o={{}} for _,n in pairs(helpers.json_to_table([==[{names}]==])) do
  local p=prototypes.entity[n] local it=p and p.items_to_place_this and p.items_to_place_this[1]
  o[n]=it and it.name or n end
rcon.print(helpers.table_to_json(o))
"""


def phase_items(phase: int) -> tuple:
    """(entities, recipes, entities outside the mall) over the phase's step templates. The mall has one assembler
    per recipe, some for later techs (nuclear, trains): its slots fill in as research unlocks them, so its recipes
    don't drive the kit's research."""
    ents, recs, core = Counter(), Counter(), Counter()
    for st in PB.steps(phase):
        if st["template"] == "nilaus-steam-power":
            continue                       # counted once, in kit() (it is a step too)
        bp = TP.decode(TP.load(st["template"])["string"])
        mall = "mall" in st["template"]
        for e in bp["entities"]:
            if e["name"] in TP.SKIP_ALWAYS:
                continue
            ents[e["name"]] += 1
            if not mall:
                core[e["name"]] += 1
                if e.get("recipe"):
                    recs[e["recipe"]] += 1
    return ents, recs, core


def kit(d: Driver, phase: int, mining: float) -> dict:
    ents, recs, core = phase_items(phase)
    steam = Counter(e["name"] for e in TP.decode(TP.load("nilaus-steam-power")["string"])["entities"]
                    if e["name"] not in TP.SKIP_ALWAYS)
    ore_per_s = sum(n * FURNACE_ORE_PER_S.get(k, 0) for k, n in ents.items())
    drills = math.ceil(ore_per_s / DRILL_ORE_PER_S * mining)
    total = ents + steam + Counter(EXTRA) + Counter({"electric-mining-drill": drills,
                                                     "transport-belt": drills * 4,     # drill rows to the ports
                                                     "medium-electric-pole": drills // 3})
    items = json.loads(json.dumps(d.lua(PLACEABLE_LUA.format(names=json.dumps(sorted(total)))) or {}))
    by_item = Counter()
    for ent, n in total.items():
        by_item[items.get(ent, ent)] += n
    # research: what the phase's assemblers are set to, and what makes every kit item (the mall replaces losses)
    core_items = {items.get(e, e) for e in set(core) | set(steam) | set(EXTRA) | {"electric-mining-drill"}}
    want = {r: True for r in set(recs) | core_items}
    tech = d.lua(TECH_LUA.format(recipes=json.dumps(want))) or {}
    techs = sorted(tech.get("techs") or [], key=lambda t: (len(t["units"]), t["count"] or 0, t["tech"]))
    beyond = [t for t in techs if set(t["units"]) - {"automation-science-pack", "logistic-science-pack",
                                                       "military-science-pack"}]
    return {"phase": phase, "items": dict(by_item.most_common()), "drills_share": mining,
            "ore_per_min_at_full_speed": round(ore_per_s * 60), "recipes_in_assemblers": dict(recs.most_common()),
            "research": [t["tech"] for t in techs if t not in beyond],
            "research_beyond_red_green_military": [t["tech"] for t in beyond],
            "not_unlockable": tech.get("missing") or []}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", type=int, default=1)
    ap.add_argument("--mining", type=float, default=0.25)
    ap.add_argument("--write", action="store_true")
    a = ap.parse_args()
    k = kit(Driver("ops-kit"), a.phase, a.mining)
    print(json.dumps(k, indent=1))
    if a.write:
        f = PB.DIR / f"kit-phase{a.phase}.json"
        f.write_text(json.dumps(k, indent=1))
        print("wrote", f)


if __name__ == "__main__":
    main()
