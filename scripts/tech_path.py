#!/usr/bin/env python3
"""Remaining research path to a target technology (default rocket-silo), from live game data.

Prints each prerequisite tech in dependency order, with research cost or trigger, what it
unlocks, and the total science packs still needed. Use --json for machine-readable output.
The roadmap (docs/roadmap.md) is checked against this rather than hand-copied recipe data.

  .venv/bin/python scripts/tech_path.py [--target rocket-silo] [--json]
"""

import argparse
import json

from driver import Driver

PATH_LUA = """
local f=game.forces.player local seen={} local order={}
local function visit(t) if seen[t.name] then return end seen[t.name]=true
  for _,p in pairs(t.prerequisites) do visit(p) end
  local packs={} for _,u in pairs(t.research_unit_ingredients or {}) do packs[#packs+1]=u.name end
  local unlocks={} for _,e in pairs(t.prototype.effects or {}) do if e.type=='unlock-recipe' then unlocks[#unlocks+1]=e.recipe end end
  local tr=t.prototype.research_trigger
  order[#order+1]={name=t.name, researched=t.researched, packs=packs, count=(not tr) and t.research_unit_count or 0,
    trigger=tr and tr.type or nil, unlocks=unlocks} end
visit(f.technologies[%s])
local function ing(r) local o={} for _,i in pairs(prototypes.recipe[r].ingredients) do o[i.name]=i.amount end return o end
rcon.print(helpers.table_to_json({techs=order, rocket_part=ing('rocket-part'),
  rocket_parts_required=prototypes.entity['rocket-silo'].rocket_parts_required}))
"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--target", default="rocket-silo")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    d = Driver("tech-path")
    r = d.lua(PATH_LUA % json.dumps(args.target))
    d.close()
    todo = [t for t in r["techs"] if not t["researched"]]
    totals: dict = {}
    for t in todo:
        for p in t["packs"]:
            totals[p] = totals.get(p, 0) + t["count"]
    out = {"target": args.target, "remaining": len(todo), "total": len(r["techs"]), "packs_needed": totals,
           "rocket_part": r["rocket_part"], "rocket_parts_required": r["rocket_parts_required"], "techs": r["techs"]}
    if args.json:
        print(json.dumps(out, indent=1))
        return
    for t in r["techs"]:
        cost = t.get("trigger") or f"{t['count']} x {'+'.join(p.replace('-science-pack', '') for p in t['packs'])}"
        print(f"{'x' if t['researched'] else ' '} {t['name']:32} {cost:48} {', '.join(t['unlocks'])}")
    print(f"\n{len(todo)}/{len(r['techs'])} techs remaining; packs needed: {json.dumps(totals)}")
    print(f"rocket: {r['rocket_parts_required']} x rocket-part, each {json.dumps(r['rocket_part'])}")


if __name__ == "__main__":
    main()
