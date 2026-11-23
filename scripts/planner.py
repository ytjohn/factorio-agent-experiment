"""Production planner from the game's own recipe data (exact for this game version and mods).

plan(d, {item: per_min, ...}) walks the recipe tree down to raw resources and returns, per item:
the rate needed, the recipe, the machine it uses (the best one the force has built for that
recipe's category, else the basic one), how many machines that takes, and how many drills the
raw ores need. With measure=True it also reads what the factory makes now (10-minute averages)
and how many machines are set to each recipe and working, and marks each step short, ok or
surplus: the bottleneck view.

Simplifications (fine for this stage of the game): no productivity modules, a recipe's byproducts
are not credited, an item made by several recipes uses the one named after it (else the first
enabled one).
"""

import json
import math

from driver import Driver

RAW = {"iron-ore", "copper-ore", "stone", "coal", "crude-oil", "water", "uranium-ore", "wood"}
MAX_DEPTH = 12

RECIPES_LUA = """
local f=game.forces.player local out={{}}
for _,item in pairs(helpers.json_to_table([==[{items}]==])) do
  local r=prototypes.recipe[item]
  if not r or r.hidden then
    r=nil
    local kind = prototypes.fluid[item] and 'has-product-fluid' or 'has-product-item'
    local first=nil
    for _,c in pairs(prototypes.get_recipe_filtered{{{{filter=kind, elem_filters={{{{filter='name', name=item}}}}}}}}) do
      local recycling=false for _,cat in pairs(c.categories) do if cat=='recycling' then recycling=true end end
      if not c.hidden and not recycling then
        first=first or c
        if f.recipes[c.name] and f.recipes[c.name].enabled then r=c break end
      end
    end
    r=r or first      -- not researched yet: still plan it (the step says researched=false)
  end
  if r then
    local ing, prod = {{}}, {{}}
    for _,i in pairs(r.ingredients) do ing[#ing+1]={{name=i.name, amount=i.amount, type=i.type}} end
    for _,p in pairs(r.products) do prod[#prod+1]={{name=p.name, amount=p.amount or ((p.amount_min+p.amount_max)/2), prob=p.probability or 1}} end
    out[item]={{recipe=r.name, t=r.energy, cats=r.categories, ing=ing, prod=prod,
               enabled=f.recipes[r.name] and f.recipes[r.name].enabled or false}}
  end
end
rcon.print(helpers.table_to_json(out))
"""

MACHINES_LUA = """
local s=game.surfaces[1] local out={{}}
for name,p in pairs(prototypes.get_entity_filtered{{{{filter='crafting-machine'}}}}) do
  if not p.hidden then
    local cats={{}} for c in pairs(p.crafting_categories or {{}}) do cats[#cats+1]=c end
    out[name]={{speed=p.get_crafting_speed(), cats=cats, built=s.count_entities_filtered{{name=name, force='player'}}, type=p.type}}
  end
end
local d={{}} for _,n in pairs({{'electric-mining-drill','burner-mining-drill'}}) do
  local p=prototypes.entity[n] if p then d[n]={{speed=p.mining_speed, built=s.count_entities_filtered{{name=n, force='player'}}}} end end
local ore={{}} for _,n in pairs(helpers.json_to_table([==[{raw}]==])) do local p=prototypes.entity[n]
  if p and p.mineable_properties then ore[n]=p.mineable_properties.mining_time end end
rcon.print(helpers.table_to_json({{machines=out, drills=d, ore_time=ore}}))
"""

MEASURE_LUA = """
local s=game.surfaces[1] local f=game.forces.player
local ist=f.get_item_production_statistics(s) local fst=f.get_fluid_production_statistics(s)
local P=defines.flow_precision_index.ten_minutes
local q=helpers.json_to_table([==[{q}]==]) local out={{rate={{}}, used={{}}, machines={{}}}}
for _,n in pairs(q.items) do
  local st = prototypes.fluid[n] and fst or ist
  out.rate[n]=st.get_flow_count{{name=n, category='input', precision_index=P}}
  out.used[n]=st.get_flow_count{{name=n, category='output', precision_index=P}}
end
local want={{}} for _,r in pairs(q.recipes) do want[r]=true end
for _,e in pairs(s.find_entities_filtered{{force='player', type={{'assembling-machine','furnace'}}}}) do
  local r=nil
  pcall(function() local x=e.get_recipe() if x then r=x.name end end)
  if not r and e.type=='furnace' then pcall(function() local p=e.previous_recipe if p then r=p.name and (p.name.name or p.name) end end) end
  if r and want[r] then
    local m=out.machines[r] or {{set=0, working=0, status={{}}}} out.machines[r]=m
    m.set=m.set+1
    if e.status==defines.entity_status.working then m.working=m.working+1 end
    local k='?' for name,v in pairs(defines.entity_status) do if v==e.status then k=name end end
    m.status[k]=(m.status[k] or 0)+1
  end
end
rcon.print(helpers.table_to_json(out))
"""


def _recipes(d: Driver, items: list) -> dict:
    return d.lua(RECIPES_LUA.format(items=json.dumps(sorted(set(items))))) or {}


def _pick_machine(machines: dict, cats: list) -> tuple[str, float] | None:
    """The machine for a recipe: the fastest built one that can make it, else the slowest that can."""
    able = [(n, m) for n, m in machines.items() if any(c in m["cats"] for c in cats)]
    if not able:
        return None
    built = [(n, m) for n, m in able if m["built"] > 0]
    n, m = max(built, key=lambda x: x[1]["speed"]) if built else min(able, key=lambda x: x[1]["speed"])
    return n, m["speed"]


def plan(d: Driver, targets: dict, measure: bool = True) -> dict:
    targets = {k: float(v) for k, v in targets.items() if float(v) > 0}
    if not targets:
        raise ValueError("targets: {item: per_min}")
    need: dict = {}
    order: list = []
    recipes: dict = {}
    frontier = dict(targets)
    for _ in range(MAX_DEPTH):
        fetch = [i for i in frontier if i not in recipes and i not in RAW]
        if fetch:
            got = _recipes(d, fetch)
            for i in fetch:
                recipes[i] = got.get(i)
        nxt: dict = {}
        for item, rate in frontier.items():
            if item not in need:
                order.append(item)
            need[item] = need.get(item, 0) + rate
            r = recipes.get(item) if item not in RAW else None
            if not r:
                continue
            made = next((p["amount"] * p["prob"] for p in r["prod"] if p["name"] == item), 1) or 1
            for ing in r["ing"]:
                nxt[ing["name"]] = nxt.get(ing["name"], 0) + rate / made * ing["amount"]
        if not nxt:
            break
        frontier = nxt
    env = d.lua(MACHINES_LUA.format(raw=json.dumps(sorted(RAW)))) or {}
    machines, drills, ore_time = env.get("machines") or {}, env.get("drills") or {}, env.get("ore_time") or {}
    drill = max(((n, x) for n, x in drills.items() if x["built"] > 0), key=lambda t: t[1]["speed"], default=None) \
        or (("electric-mining-drill", drills["electric-mining-drill"]) if "electric-mining-drill" in drills else None)
    steps, raw = [], {}
    for item in order:
        rate = need[item]
        r = recipes.get(item) if item not in RAW else None
        if item in RAW or not r:
            row = {"item": item, "per_min": round(rate, 1), "raw": True}
            if item in ore_time and drill and item != "crude-oil":     # crude comes from pumpjacks
                per_drill = drill[1]["speed"] / ore_time[item] * 60
                row.update({"drill": drill[0], "drills": round(rate / per_drill, 1)})
            raw[item] = row
            continue
        made = next((p["amount"] * p["prob"] for p in r["prod"] if p["name"] == item), 1) or 1
        mc = _pick_machine(machines, r["cats"])
        row = {"item": item, "per_min": round(rate, 1), "recipe": r["recipe"], "seconds": r["t"], "makes": made,
               "researched": r["enabled"]}
        if mc:
            n_mach = rate / made * r["t"] / 60 / mc[1]
            row.update({"machine": mc[0], "machines": round(n_mach, 2), "build": max(1, math.ceil(n_mach - 0.05))})
        steps.append(row)
    out = {"targets": targets, "steps": steps, "raw": list(raw.values())}
    if measure:
        q = {"items": [s["item"] for s in steps] + list(raw), "recipes": [s["recipe"] for s in steps]}
        m = d.lua(MEASURE_LUA.format(q=json.dumps(q))) or {}
        for row in steps + list(raw.values()):
            have = (m.get("rate") or {}).get(row["item"], 0) or 0
            row["making_per_min"] = round(have, 1)
            used = (m.get("used") or {}).get(row["item"], 0) or 0
            row["used_per_min"] = round(used, 1)
            if not row.get("raw"):
                mm = (m.get("machines") or {}).get(row["recipe"]) or {"set": 0, "working": 0, "status": {}}
                row["machines_set"], row["machines_working"] = mm["set"], mm["working"]
                if mm["set"] and mm["working"] < mm["set"]:
                    row["machine_status"] = mm["status"]
            ratio = have / row["per_min"] if row["per_min"] else 0
            row["verdict"] = "short" if ratio < 0.9 else ("surplus" if ratio > 1.5 else "ok")
        short = [r for r in steps + list(raw.values()) if r["verdict"] == "short"]
        # the deepest short step is where to start: everything above it waits on it
        depth = {item: i for i, item in enumerate(order)}
        short.sort(key=lambda r: -depth.get(r["item"], 0))
        out["bottlenecks"] = [_why(r) for r in short[:6]]
        out["surplus"] = [f"{r['item']}: need {r['per_min']}/min, making {r['making_per_min']}/min"
                          for r in steps + list(raw.values()) if r["verdict"] == "surplus"]
    out["how"] = ("per_min is what the targets need; machines is how many of that machine it takes (build = rounded up). "
                  "making_per_min is the factory's 10-minute average now. Fix bottlenecks from the top of the list "
                  "(the deepest input first); don't add to a surplus.")
    return out


def _why(r: dict) -> str:
    s = f"{r['item']}: need {r['per_min']}/min, making {r['making_per_min']}/min"
    if r.get("raw"):
        return s + (f" ({r['drills']} {r['drill']}s' worth)" if r.get("drills") else "")
    have, want = r.get("machines_set", 0), r.get("build", 0)
    if have < want:
        s += f"; {have} {r.get('machine')} set to it, needs {want}"
    elif r.get("machines_working", 0) < have:
        s += f"; {r['machines_working']}/{have} machines working ({r.get('machine_status')})"
    if r.get("researched") is False:
        s += "; recipe NOT researched yet"
    return s
