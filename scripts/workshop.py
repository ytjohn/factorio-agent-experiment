"""Workshop: hand-fed assemblers batch-making construction items (Michael Hendricks's way to bootstrap).

A workshop and a mall serve the same purpose: the items blocks are built from (gears, inserters, belts,
poles, furnaces, assemblers). The difference is the feeding: a workshop's assemblers are filled by bodies
(hands are its normal work, not a fault); a mall's are fed by belts (it is judged like any production
area). Neither feeds science: a science area makes its own gears, inserters and belts from plates.

An assembler crafts slower than a body (assembler 1: 0.5, assembler 2: 0.75, a body 1), but 16 of them run at
once while the bodies walk, mine and build: about 12 bodies of crafting. These jobs make a workshop cheap in
tool calls: load every assembler in the area for N crafts in one job, collect all the outputs in another.
"""

import json

import actions as A
import behaviors as B

MACHINES_LUA = """
local s=game.surfaces[1] local out={}
local names={} for k,v in pairs(defines.entity_status) do names[v]=k end
for _,b in pairs(helpers.json_to_table([==[BOXES]==])) do
  for _,e in pairs(s.find_entities_filtered{area={{b[1],b[2]},{b[3],b[4]}},type='assembling-machine',force='player'}) do
    local r=e.get_recipe()
    local outv={} local o=e.get_inventory(defines.inventory.crafter_output)
    if o then for _,it in pairs(o.get_contents()) do outv[it.name]=(outv[it.name] or 0)+it.count end end
    local inv={} local i=e.get_inventory(defines.inventory.crafter_input)
    if i then for _,it in pairs(i.get_contents()) do inv[it.name]=(inv[it.name] or 0)+it.count end end
    out[#out+1]={name=e.name, x=e.position.x, y=e.position.y, recipe=r and r.name or nil, status=names[e.status],
                 output=outv, input=inv}
  end
end
rcon.print(helpers.table_to_json(out))
"""

RECIPE_LUA = """
local r=game.forces.player.recipes[RECIPE]
if not r then rcon.print('{"missing":true}') return end
local ing={} for _,i in pairs(r.ingredients) do if i.type=='item' then ing[i.name]=i.amount end end
local prod={} for _,p in pairs(r.products) do if p.type=='item' then prod[p.name]=p.amount or 1 end end
rcon.print(helpers.table_to_json({enabled=r.enabled, ingredients=ing, products=prod, energy=r.energy}))
"""


def machines(d, boxes: list) -> list:
    return d.lua(MACHINES_LUA.replace("BOXES", json.dumps(boxes))) or []


def recipe(d, name: str) -> dict:
    r = d.lua(RECIPE_LUA.replace("RECIPE", json.dumps(name))) or {}
    if r.get("missing"):
        raise A.ActionError(f"no recipe {name}")
    if not r.get("enabled"):
        raise A.ActionError(f"{name} is not researched yet")
    return r


def load(d, agent: str, boxes: list, recipe_name: str, crafts: int, machines_max: int | None = None) -> dict:
    """Set `recipe_name` on the workshop's assemblers (those already on it first, then idle ones with no recipe or
    nothing in them) and fill each with ingredients for `crafts` crafts, from this body's inventory."""
    r = recipe(d, recipe_name)
    ms = machines(d, boxes)
    if not ms:
        raise A.ActionError("no assemblers in this workshop's blocks: place some first")
    same = [m for m in ms if m.get("recipe") == recipe_name]
    free = [m for m in ms if m.get("recipe") != recipe_name and (not m.get("recipe") or (not m.get("input") and not m.get("output")))]
    use = (same + free)[: machines_max or len(ms)]
    if not use:
        busy = sorted({m.get("recipe") for m in ms})
        raise A.ActionError(f"every assembler here is busy on another recipe ({busy}): collect them, or pass fewer "
                            "machines, or set one free with fac_set_recipe")
    inv = A.inventory(d, agent)
    per = {k: v * crafts for k, v in r["ingredients"].items()}
    can = min((inv.get(k, 0) // v for k, v in per.items()), default=0) if per else 0
    if can == 0:
        short = {k: v - inv.get(k, 0) for k, v in per.items() if inv.get(k, 0) < v}
        raise A.ActionError(f"this body can't fill even one assembler for {crafts} crafts of {recipe_name}: short {short} "
                            "(fac_fetch the ingredients first)")
    use = use[:can]
    here = A.position(d, agent)
    use.sort(key=lambda m: A.dist(here, m))
    loaded, errors = [], []
    for m in use:
        pos = {"x": m["x"], "y": m["y"]}
        try:
            B._near(d, agent, pos)
            if m.get("recipe") != recipe_name:
                A._ok(d.call(agent, "set_entity_recipe", m["name"], pos, recipe_name), f"set recipe on {m['name']}")
            for item, n in per.items():
                A.put(d, agent, m["name"], pos, "input", item, n)
            loaded.append(pos)
        except Exception as exc:
            errors.append(f"({m['x']},{m['y']}): {str(exc)[:80]}")
            if len(errors) > 3:
                break
    made = {k: v * crafts * len(loaded) for k, v in r["products"].items()}
    secs = r.get("energy", 0.5) * crafts / (0.75 if any("2" in m["name"] for m in use) else 0.5)
    return {"recipe": recipe_name, "assemblers_loaded": len(loaded), "crafts_each": crafts, "will_make": made,
            "ready_in_about_s": round(secs), "errors": errors,
            "machines_not_used": len(ms) - len(loaded),
            "next": "fac_workshop_collect when they finish; the body is free meanwhile"}


def collect(d, agent: str, boxes: list, item: str | None = None) -> dict:
    """Take every finished item out of the workshop's assemblers into this body, nearest first."""
    ms = [m for m in machines(d, boxes) if m.get("output") and (item is None or m["output"].get(item))]
    if not ms:
        return {"collected": {}, "note": "nothing finished yet (fac_workshop_status shows progress)"}
    here = A.position(d, agent)
    ms.sort(key=lambda m: A.dist(here, m))
    got, errors = {}, []
    for m in ms:
        pos = {"x": m["x"], "y": m["y"]}
        for it, n in m["output"].items():
            if item and it != item:
                continue
            try:
                B._near(d, agent, pos)
                A.take(d, agent, m["name"], pos, "output", it, n)
                got[it] = got.get(it, 0) + n
            except Exception as exc:
                errors.append(f"({m['x']},{m['y']}) {it}: {str(exc)[:80]}")
    return {"collected": got, "from_assemblers": len(ms), "errors": errors[:4], "inventory": A.inventory(d, agent)}


def status(d, boxes: list) -> dict:
    ms = machines(d, boxes)
    by: dict = {}
    for m in ms:
        k = m.get("recipe") or "(no recipe)"
        row = by.setdefault(k, {"assemblers": 0, "working": 0, "finished": {}, "still_in": {}})
        row["assemblers"] += 1
        row["working"] += m.get("status") == "working"
        for it, n in (m.get("output") or {}).items():
            row["finished"][it] = row["finished"].get(it, 0) + n
        for it, n in (m.get("input") or {}).items():
            row["still_in"][it] = row["still_in"].get(it, 0) + n
    return {"assemblers": len(ms), "by_recipe": by}
